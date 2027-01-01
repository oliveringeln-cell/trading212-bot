"""Generalprobe: das echte Programm im ETF-Modus gegen ein nachgebautes Trading 212, mit echten Kursen von Yahoo und in echter Zeit.

    python -m sim.generalprobe --stand HEAD --plan kurz      rund 50 Minuten, geht zu jeder Tageszeit (die Uhr des Bots wird verstellt)
    python -m sim.generalprobe --stand HEAD --plan tag       ein ganzer Handelstag in echter Zeit, morgens vor 9 Uhr starten
                                                             (oder am Abend davor mit --ab 08:50, dann wartet er so lange)
    python -m sim.generalprobe --von ALT --stand NEU --plan umstieg      rund 17 Minuten: ein Update wie auf dem Server, der Bot hält gerade Stücke
    (dazu --daten ORDNER: mit einer Kopie von data/ des echten Übungs-Bots und der echten Uhrzeit, rund 9 Minuten)

Was die Zufallstests nicht prüfen, prüft diese Probe: Programmstart, Dashboard, echte Verbindungen und Zeitgrenzen, der Kursabruf im
eigenen Prozess, Abbruch und Neustart des Programms. Sie braucht kein Konto und keinen Schlüssel, Trading 212 ist dabei gesperrt.
Ergebnis: data/generalprobe/<Zeit>/bericht.md, daneben der Ordner des Bots mit Log und Journal.
Exit-Code: 0 = alles in Ordnung, 1 = Fehler gefunden, 2 = heute nicht spielbar (die Taktik will heute nicht kaufen)."""
from __future__ import annotations

import argparse
import datetime as dt
import html.parser
import importlib.util
import io
import json
import os
import pathlib
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from zoneinfo import ZoneInfo

from sim.generalprobe import broker

WURZEL = pathlib.Path(__file__).resolve().parents[2]
BERLIN, NEW_YORK = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")
TITEL, YAHOO = "SXRVd_EQ", "SXRV.DE"
EINSTELLUNGEN = {"strategy_mode": "etf", "etf_taktik": "h1_bremse", "etf_einsatz_pct": 50.0, "auto_start": True, "desktop_notifications_enabled": False}
WINDOWS = os.name == "nt"
TABU = {8000: "dem echten Bot", 8010: "dem Übungsbot"}        # Ports, auf denen ein Bot mit Konto laufen kann
AUFGERAEUMT = "keine Order unterwegs"                         # das schreibt der Bot ins Log, wenn er sauber endet
RUECKSCHAU = 15                                               # so viele Handelstage weit sucht die Probe nach Tagen, an denen gekauft wird. Weiter geht
                                                              # es nicht: Der Bot prüft den Kurs am letzten Schluss und fragt dafür nur einen Monat ab
ERSATZTAKTIK = "halten_nasdaq"                                # kauft an jedem Tag, für Wochen, in denen die eigentliche Taktik nichts halten will
ZIEL_GEDULD = 700.0                                           # Sekunden. Scheitert ein Kursabruf, versucht es der Bot erst nach 600 wieder


class NichtSpielbar(Exception):
    """Die Taktik will heute nicht kaufen. Am Bot liegt das nicht, aber ohne Bestand gibt es nichts zu prüfen."""


def tagesschluss(symbol: str):
    """Schlusskurse der letzten zwei Jahre von Yahoo, dieselben, die der Bot bekommt"""
    import yfinance as yf
    kurse = yf.Ticker(symbol).history(period="2y", interval="1d")["Close"].dropna()
    if not len(kurse):
        raise SystemExit(f"Yahoo liefert keine Schlusskurse für {symbol}, die Probe geht so nicht.")
    return kurse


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


def kurzer_name(stand: str) -> str:
    return subprocess.run(["git", "-C", str(WURZEL), "rev-parse", "--short", stand], capture_output=True, text=True, check=True).stdout.strip()


def voller_pfad(python: str) -> str:
    """Der Bot startet in einem anderen Ordner. Ein Pfad wie „venv/bin/python“ ginge dort ins Leere."""
    pfad = os.path.abspath(shutil.which(python) or python)    # ohne Verknüpfungen aufzulösen, sonst wäre die venv weg
    if not os.path.exists(pfad):
        raise SystemExit(f"Dieses Python gibt es nicht: {pfad}")
    return pfad


class Probe:
    programm = pathlib.Path(__file__).with_name("bot.py")     # In den Tests steht hier ein kleines Ersatzprogramm
    neustart_nach = 15.0                                      # Sekunden, wie beim Dienst auf dem Server
    port_geduld = 20.0                                        # so lange darf der Port nach einem Absturz noch besetzt sein
    runde_geduld = 180.0                                      # so lange darf nach einer Störung der nächste Durchlauf dauern (sonst einer je Minute)
    start_sperre = threading.Lock()
    leitung = None                                            # siehe _umgebung
    ausgelassen: tuple = ()                                   # was diesmal nicht geprüft werden konnte
    soll = 0                                                  # so viele Orders darf der Bot bis jetzt abgeschickt haben, siehe stimmt
    nicht_spielbar = ""
    morgen = None                                             # der nächste echte Handelstag, siehe _naechster_tag
    hinweis = ""                                              # steht gleich am Anfang im Bericht

    def __init__(self, a):
        if a.port in TABU:
            raise SystemExit(f"Port {a.port} gehört {TABU[a.port]}. Die Probe braucht einen eigenen, zum Beispiel 8020.")
        if WINDOWS and not importlib.util.find_spec("psutil"):
            raise SystemExit("Es fehlt psutil (für „Der Rechner schläft“): python -m pip install psutil")
        self.a, self.python = a, voller_pfad(a.python)
        self.ordner = pathlib.Path(a.ziel or WURZEL / "data" / "generalprobe" / time.strftime("%Y-%m-%d_%H%M%S")).resolve()
        self.bot_ordner = self.ordner / "bot"
        self.daten = self.bot_ordner / "data"
        self.zeilen, self.fehler, self.starts, self.prozess = [], 0, 0, None
        self.soll_laufen = False
        self.bot_ordner.mkdir(parents=True)                   # gibt es ihn schon, ist hier Schluss: _auspacken löscht darin
        (self.bot_ordner / "settings.local.json").write_text(json.dumps(EINSTELLUNGEN, indent=2), encoding="utf-8")
        self.stand = self._auspacken(a.von or a.stand)
        kal, taktiken = self._modul("app/kalender.py"), self._modul("app/strategy/etf_ziel.py")
        if a.plan == "tag":
            self._vorschau(taktiken.taktik(EINSTELLUNGEN["etf_taktik"]))
        self._startzeit(kal)
        self.kurs, self.tag, self.spieltage, self.schluss = Kurs(), 0, [], {}
        if a.plan == "kurz" or (a.plan == "umstieg" and not a.daten):
            tage = self._waehle_tage(kal, taktiken)
            self.spieltage = [dt.datetime.combine(tag, dt.time(10, 2), BERLIN) for tag in tage]
            if a.plan == "umstieg" and (morgen := self._naechster_tag(kal, self.schluss)):
                self.morgen = dt.datetime.combine(morgen, dt.time(10, 2), BERLIN)
            if not tage:
                self.nicht_spielbar = f"An keinem der letzten {RUECKSCHAU} Handelstage will die Taktik kaufen."
        self.versatz = self.spieltage[0].timestamp() - time.time() if self.spieltage else 0.0
        self.konto = broker.Konto(a.bar, self.kurs, self.uhr, lambda t: self._boerse_offen(kal, t))
        if a.daten:
            self._uebernehmen(pathlib.Path(a.daten))
        self.server, self.adresse = broker.starte(self.konto)
        threading.Thread(target=self._aufpassen, daemon=True).start()

    # ---- Vorbereiten
    def _auspacken(self, stand: str) -> str:
        """Legt genau diesen Stand in den Ordner des Bots, keine .env. Liegt dort schon einer, geht es wie bei einem Update auf dem Server: Der
        alte ist danach weg, nur data/ und die Einstellungen dieses Rechners bleiben. Gibt den kurzen Namen des Standes zurück."""
        for x in self.bot_ordner.iterdir():
            if x.name not in ("data", "settings.local.json"):
                shutil.rmtree(x) if x.is_dir() else x.unlink()
        kurz = kurzer_name(stand)
        archiv = subprocess.run(["git", "-C", str(WURZEL), "archive", "--format=zip", stand], capture_output=True, check=True).stdout
        zipfile.ZipFile(io.BytesIO(archiv)).extractall(self.bot_ordner)
        if (self.bot_ordner / ".env").exists() or not (self.bot_ordner / "app" / "etf_modus.py").exists():
            raise SystemExit("Der Stand kennt den ETF-Modus nicht, oder eine .env liegt darin. Abgebrochen.")
        return kurz

    def _uebernehmen(self, quelle: pathlib.Path) -> None:
        """Fängt mit einer Kopie von data/ des echten Übungs-Bots an. Das nachgebaute Konto bekommt denselben Bestand und genauso viel Geld, sonst
        spräche der Not-Aus an. konto.json bleibt weg: Darin steht der Fingerabdruck des echten Kontos, der Bot hielte dieses für ein fremdes."""
        shutil.copytree(quelle, self.daten, ignore=shutil.ignore_patterns("konto.json*", "*.log", "*.log.*", "cache"))
        db = sqlite3.connect(self.daten / "journal.db")
        offen = db.execute("SELECT ticker, quantity, entry_price, t212_entry_order_id FROM trades WHERE status = 'open'").fetchall()
        db.close()
        k, wache = self.konto, self.merkzettel("equity_guard.json")
        bestand = sum(stueck * self.kurs(titel) for titel, stueck, _, _ in offen)
        geld = float(wache.get("last_equity") or wache.get("peak") or self.a.bar + bestand)     # ohne Notiz des Not-Aus: das Startgeld
        with k.schloss:
            for i, (titel, stueck, kurs, nr) in enumerate(offen):
                k.bot[titel] += stueck
                k.einstand[titel] = kurs
                k.orders.append(dict(id=int(nr) if str(nr or "").isdigit() else 900_000_000 + i, titel=titel, menge=stueck, art="MARKET", herkunft="API",
                                     preis=None, status="FILLED", voll=stueck, kurs=kurs, erstellt=self.uhr() - 86400, faellig=0.0,
                                     fertig=time.monotonic() - 3600, bargeld=-stueck * kurs))
            k.bar = geld - bestand
            k.staende.append((time.monotonic() - 3600, {t: (q, k.einstand[t]) for t, q in k.bot.items()}, k.bar))

    def _modul(self, datei: str, stand: str = ""):
        """Lädt eine einzelne Datei des Bots, aus dem Ordner oder aus diesem Stand. Nur für solche, die nichts vom Rest des Bots brauchen."""
        pfad = self.bot_ordner / datei
        if stand:
            pfad = self.ordner / f"alt_{pathlib.Path(datei).name}"
            pfad.write_bytes(subprocess.run(["git", "-C", str(WURZEL), "show", f"{stand}:{datei}"], capture_output=True, check=True).stdout)
        spec = importlib.util.spec_from_file_location("probe_" + pfad.stem, pfad)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        return modul

    @staticmethod
    def _vorschau(taktik) -> None:
        """Nur ein Hinweis, bevor die Probe vielleicht eine ganze Nacht wartet. Was wirklich gilt, rechnet der Bot am Morgen selbst."""
        ziel, grund = taktik.ziel({s: tagesschluss(s) for s in taktik.signale})
        kauft = ziel[YAHOO] > taktik.schwelle
        print(f"Nach den Schlusskursen von jetzt will die Taktik {'kaufen' if kauft else 'NICHT kaufen, dann endet die Probe gleich nach dem Start'}: "
              f"Ziel {ziel[YAHOO] * EINSTELLUNGEN['etf_einsatz_pct'] / 100:.1%}, {grund}", flush=True)

    def _startzeit(self, kal) -> None:
        """Wartet, bis es losgeht (--ab). Der Plan „tag“ braucht einen Handelstag und muss vor dem ersten Handel anfangen."""
        start = dt.datetime.now(BERLIN)
        if self.a.ab:
            start = dt.datetime.combine(start.date(), dt.time.fromisoformat(self.a.ab), BERLIN)
            start += dt.timedelta(days=start.timestamp() <= time.time())
        if self.a.plan == "tag" and not kal.xetra_offen(start.date()):
            raise SystemExit(f"Am {start:%d.%m.%Y} ist die Börse zu. An solchen Tagen geht nur --plan kurz.")
        if self.a.plan == "tag" and start.time() > dt.time(9, 10):
            raise SystemExit("Der Plan „tag“ muss vor 9:10 Uhr anfangen. Für morgen früh: --ab 08:50")
        if self.a.ab:
            print(f"Warte bis {start:%d.%m. %H:%M} Uhr", flush=True)
            while time.time() < start.timestamp():
                time.sleep(min(60, max(0.5, start.timestamp() - time.time())))

    @staticmethod
    def _boerse_offen(kal, t: float) -> bool:
        z = dt.datetime.fromtimestamp(t, BERLIN)
        return kal.xetra_offen(z.date()) and 540 <= z.hour * 60 + z.minute < kal.xetra_schluss(z.date())

    @staticmethod
    def _letzte_handelstage(kal) -> list[dt.date]:
        """Die letzten Handelstage, älteste zuerst. Heute zählt mit, sobald gehandelt wird."""
        jetzt = dt.datetime.now(BERLIN)
        tag, tage = jetzt.date(), []
        while len(tage) < RUECKSCHAU:
            if kal.xetra_offen(tag) and (tag != jetzt.date() or jetzt.hour >= 10):
                tage.insert(0, tag)
            tag -= dt.timedelta(days=1)
        return tage

    def _waehle_tage(self, kal, taktiken) -> list[dt.date]:
        """Die letzten drei Tage, an denen die Taktik kauft. Liegt der Nasdaq seit Wochen unter seinen Durchschnitten, findet sie keine. Dann spielt
        die Probe mit der Ersatztaktik, die immer kauft. Sonst ginge gerade in einem langen Einbruch kein Update mehr."""
        echte, zur_wahl = taktiken.taktik(EINSTELLUNGEN["etf_taktik"]), self._letzte_handelstage(kal)
        self.schluss = {s: tagesschluss(s) for s in {*echte.signale, YAHOO}}
        tage = self._kauftage(zur_wahl, kal, echte, self.schluss, self.kurs.wert)
        if len(tage) < 3 and all(self._kennt(stand, ERSATZTAKTIK) for stand in (self.a.von, self.a.stand) if stand):
            ersatz = taktiken.taktik(ERSATZTAKTIK)
            self.schluss |= {s: tagesschluss(s) for s in ersatz.signale if s not in self.schluss}
            mehr = self._kauftage(zur_wahl, kal, ersatz, self.schluss, self.kurs.wert)
            if len(mehr) > len(tage):
                self.hinweis = (f"die Taktik {echte.key} will an zu wenigen der letzten {RUECKSCHAU} Handelstage kaufen ({len(tage)}). Gespielt wird mit "
                                f"{ERSATZTAKTIK}{f', erst der nächste echte Handelstag wieder mit {echte.key}' if self.a.plan == 'umstieg' else ''}")
                self.einstellen(etf_taktik=ERSATZTAKTIK)
                tage = mehr
        return tage[-3:]

    @staticmethod
    def _kennt(stand: str, taktik: str) -> bool:
        """Gibt es diese Taktik in dem Stand schon?"""
        datei = subprocess.run(["git", "-C", str(WURZEL), "show", f"{stand}:app/strategy/etf_ziel.py"], capture_output=True)
        return f'"{taktik}"'.encode() in datei.stdout

    @staticmethod
    def _kauftage(tage: list[dt.date], kal, taktik, kurse: dict, kurs: float) -> list[dt.date]:
        """An welchen dieser Tage kauft der Bot aus dem leeren Depot heraus? Gerechnet mit seiner eigenen Taktik und den Schlusskursen bis zum
        Tag davor. Der Bot bekommt auch an einem früheren Tag den Kurs von heute. Der darf nicht weit neben dem Schluss davor liegen, sonst
        hielte er ihn für einen Datenfehler (Grenze 7 %)."""
        gut = []
        for tag in tage:
            davor = {s: k[[z.date() < tag for z in k.index]] for s, k in kurse.items()}
            schluss = davor[YAHOO]
            if (taktik.ziel(davor)[0][YAHOO] > taktik.schwelle and schluss.index[-1].date() == kal.letzter_handelstag_vor(tag, YAHOO)
                    and abs(kurs / float(schluss.iloc[-1]) - 1) < 0.05):
                gut.append(tag)
        return gut

    @staticmethod
    def _naechster_tag(kal, kurse: dict) -> dt.date | None:
        """Der nächste echte Handelstag, wenn die Schlusskurse dafür schon feststehen: abends ab 22:15 Uhr, nachts, früh vor 9 Uhr und am
        Wochenende. Sonst None. Solange noch gehandelt wird, ändern sich die Kurse, und Regie und Bot rechneten mit verschiedenen."""
        hier = dt.datetime.now(BERLIN)
        drueben = hier.astimezone(NEW_YORK)
        if (kal.xetra_offen(hier.date()) and 540 <= hier.hour * 60 + hier.minute < kal.xetra_schluss(hier.date()) + 20
                or kal.us_offen(drueben.date()) and 570 <= drueben.hour * 60 + drueben.minute < kal.us_schluss(drueben.date()) + 15):
            return None
        tag = hier.date() + dt.timedelta(days=hier.hour >= 9)
        while not kal.xetra_offen(tag):
            tag += dt.timedelta(days=1)
        return tag if all(k.index[-1].date() == kal.letzter_handelstag_vor(tag, s) for s, k in kurse.items()) else None

    def uhr(self) -> float:
        return time.time() + self.versatz

    # ---- Programm starten und beenden
    def _umgebung(self) -> dict[str, str]:
        """Umgebung für den Bot: ohne die Schlüssel, die auf diesem Rechner vielleicht gesetzt sind, und mit der Adresse des Nachbaus.
        PROBE_LEITUNG: Über diesen Port merkt der Bot, dass die Regie weg ist, siehe bot.py."""
        if self.leitung is None:
            self.leitung = socket.create_server(("127.0.0.1", 0))
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("T212_", "ENABLE_LIVE", "DASHBOARD_", "TWELVEDATA_", "PUSH_"))}
        env.update(T212_API_KEY="generalprobe", T212_API_SECRET="kein-echter-schluessel", T212_ENVIRONMENT="practice", ENABLE_LIVE_TRADING="false",
                   DASHBOARD_HOST="127.0.0.1", DASHBOARD_PORT=str(self.a.port), PROBE_BROKER=self.adresse, PROBE_VERSATZ=str(self.versatz),
                   PROBE_LEITUNG=str(self.leitung.getsockname()[1]), PROBE_UHR=str(self.ordner / "uhr.txt"), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        return env

    def _port_frei(self) -> None:
        """Antwortet auf dem Port schon jemand, gingen Pause, Einstellungen und Kill-Switch an ein fremdes Programm, im schlimmsten Fall an
        einen echten Bot. Nach einem Absturz kann es einen Moment dauern, bis der Port wieder frei ist."""
        ende = time.monotonic() + self.port_geduld
        while True:
            with socket.socket() as s:
                s.settimeout(2)
                if s.connect_ex(("127.0.0.1", self.a.port)) != 0:
                    return
            if time.monotonic() > ende:
                raise RuntimeError(f"Auf Port {self.a.port} antwortet schon ein anderes Programm. Mit --port einen freien wählen.")
            time.sleep(1)

    def _start(self) -> None:
        self._port_frei()
        self._uhr_aufschreiben()
        self.daten.mkdir(exist_ok=True)
        with open(self.daten / "konsole.log", "ab") as log:
            log.write(f"\n=== Start {self.starts + 1} um {time.strftime('%H:%M:%S')} ===\n".encode())
            log.flush()
            self.prozess = subprocess.Popen([self.python, "-W", "ignore", str(self.programm)], cwd=self.bot_ordner, env=self._umgebung(),
                                            stdout=log, stderr=log, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)
        self.starts += 1

    def starten(self) -> None:
        with self.start_sperre:
            self._start()
            self.soll_laufen = True                           # erst jetzt: Sonst sähe der Aufpasser noch das alte Programm und startete ein zweites

    def _aufpassen(self) -> None:
        """Wie uebungsbot-starten.py und der Dienst auf dem Server: Endet das Programm von selbst, startet es nach 15 Sekunden wieder."""
        while True:
            time.sleep(1)
            alt = self.prozess
            if not self.soll_laufen or alt is None or alt.poll() is None:
                continue
            self.sage(f"Programm beendet (Code {alt.returncode}), Neustart in {self.neustart_nach:.0f} s")
            time.sleep(self.neustart_nach)
            with self.start_sperre:
                if self.soll_laufen and self.prozess is alt:  # sonst hat die Regie es inzwischen selbst beendet oder neu gestartet
                    try:
                        self._start()
                    except Exception as exc:
                        self.soll_laufen = False
                        self.pruefe("Neustart", False, str(exc))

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
    def lade(self, pfad: str, inhalt: dict | None = None, warten: float = 15.0) -> bytes:
        """Fragt das Dashboard des Probe-Bots. Läuft er gerade nicht, dann niemanden: Ein anderer könnte inzwischen auf dem Port antworten."""
        if self.prozess is None or self.prozess.poll() is not None:
            raise ConnectionError("das Programm läuft nicht")
        daten = None if inhalt is None else json.dumps(inhalt).encode()
        anfrage = urllib.request.Request(f"http://127.0.0.1:{self.a.port}{pfad}", daten, {"Content-Type": "application/json"},
                                         method="GET" if inhalt is None else "POST")
        with urllib.request.urlopen(anfrage, timeout=warten) as antwort:
            return antwort.read()

    def http(self, pfad: str, inhalt: dict | None = None, warten: float = 15.0):
        return json.loads(self.lade(pfad, inhalt, warten))

    def dashboard(self) -> None:
        """Jede Seite des Dashboards antwortet, auch im ETF-Modus. Leer sein darf nur die Tabelle zum Herunterladen, und nur solange noch nie
        gehandelt wurde."""
        kaputt, gehandelt = [], self._im_journal("SELECT 1 FROM trades LIMIT 1")
        for pfad in ("/", "/api/status", "/api/settings", "/api/watchlist", "/api/journal", "/api/stats", "/api/stats/detail", "/api/journal/export",
                     "/api/notifications", "/api/health"):
            try:
                if not self.lade(pfad) and (gehandelt or pfad != "/api/journal/export"):
                    kaputt.append(f"{pfad} ist leer")
            except OSError as exc:
                kaputt.append(f"{pfad}: {exc}")
        self.pruefe("alle Seiten des Dashboards antworten", not kaputt, ", ".join(kaputt))

    def status(self) -> str:
        try:
            return str(self.http("/api/status")["status"])
        except (OSError, ValueError, KeyError):
            return "keine Antwort"

    def durchlauf(self) -> tuple[str, str]:
        """(wann der letzte Durchlauf des Bots zu Ende war, woran er scheiterte), beides leer, wenn es nichts gibt"""
        try:
            s = self.http("/api/status")
            return str(s.get("last_loop_at") or ""), str(s.get("last_error") or "")
        except (OSError, ValueError):
            return "", "keine Antwort"

    def _im_journal(self, frage: str) -> list[tuple]:
        """Liest im Journal des Bots. Die Verbindung geht gleich wieder zu, sonst hielte sie die Datei fest."""
        db = sqlite3.connect(f"file:{(self.daten / 'journal.db').as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            return db.execute(frage).fetchall()
        finally:
            db.close()

    def journal(self) -> float:
        """So viele Stück hält der Bot laut seinem Journal."""
        if not (self.daten / "journal.db").exists():
            return 0.0
        return float(self._im_journal("SELECT COALESCE(SUM(quantity), 0) FROM trades WHERE status = 'open'")[0][0])

    def bestellt(self) -> int:
        """So oft hat der Bot eine Order abgeschickt. Es zählen auch die, die nicht ankamen oder abgelehnt wurden."""
        return sum(n for schluessel, n in list(self.konto.aufrufe.items()) if schluessel.startswith("POST /equity/orders/"))

    def merkzettel(self, name: str) -> dict:
        """Eine der kleinen Dateien, in denen sich der Bot etwas merkt. Leer, wenn es sie nicht gibt oder er gerade hineinschreibt."""
        try:
            return json.loads((self.daten / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def zustand(self) -> dict:
        return self.merkzettel("etf_modus.json")

    def gesamt(self) -> float:
        """So viel ist im Konto: Bargeld und Stücke, zum Kurs von jetzt."""
        return self.konto.bar + (self.konto.bot[TITEL] + self.konto.mensch[TITEL]) * self.kurs(TITEL)

    def anteil(self) -> float:
        """So viel davon steckt in den Stücken des Bots."""
        return self.konto.bot[TITEL] * self.kurs(TITEL) / self.gesamt()

    def rechne_ziel(self, prozent: float, stand: str = "") -> float:
        """Das Ziel für heute, von der Regie gerechnet: mit der Taktik, die gerade eingestellt ist, aus der Fassung, die gerade im Ordner liegt (oder
        aus diesem Stand), und mit den Schlusskursen bis gestern."""
        heute = dt.datetime.fromtimestamp(self.uhr(), BERLIN).date()
        taktik = self._modul("app/strategy/etf_ziel.py", stand).taktik(self.eingestellt()["etf_taktik"])
        for symbol in taktik.signale:
            if symbol not in self.schluss:                    # eine neue Fassung kann mehr Kurse brauchen als die alte
                self.schluss[symbol] = tagesschluss(symbol)
        return taktik.ziel({s: k[[z.date() < heute for z in k.index]] for s, k in self.schluss.items()})[0][YAHOO] * prozent / 100

    def alte_formel(self, prozent: float, neu: float) -> None:
        """Die Regie rechnet mit der Taktik-Datei der Fassung nach, die sie gerade prüft. Steckt ein Fehler in deren Formel, bestätigt sie sich selbst.
        Deshalb rechnet hier auch die alte Fassung. Ein Unterschied kann gewollt sein, darum ist er nur ein Hinweis."""
        if self.a.plan != "umstieg" or not self._kennt(self.a.von, self.eingestellt()["etf_taktik"]):
            return
        try:
            alt = self.rechne_ziel(prozent, self.a.von)
        except Exception as exc:                              # zum Beispiel hieß dort etwas anders
            self.sage(f"HINWEIS die Formel der alten Fassung lässt sich nicht vergleichen ({type(exc).__name__}: {exc})")
            return
        if abs(alt - neu) > 0.001:
            self.sage(f"HINWEIS die alte Fassung käme für diesen Tag auf {alt:.2%} statt {neu:.2%}. Wurde die Taktik mit Absicht geändert?")

    def bild(self) -> dict:
        """Was bei einem Wechsel der Fassung gleich bleiben muss."""
        journal = self._im_journal("SELECT id, ticker, quantity, entry_price, status, exit_price, pnl_abs FROM trades ORDER BY id")
        z, wache = self.zustand(), self.merkzettel("equity_guard.json")
        log = (self.daten / "bot.log").read_text(encoding="utf-8", errors="replace")
        return {"Journal": journal, "Zustand": {n: z.get(n) for n in ("bestand", "eigene", "tag", "ziel", "schritte", "erledigt")},
                "Höchststand für den Not-Aus": wache.get("peak"), "Not-Aus": wache.get("halted"), "Einstellungen": self.http("/api/settings"),
                "Kaufsperre": (self.daten / "order_unklar.json").exists(), "Fehler im Log": log.count("[ERROR]") + log.count("[CRITICAL]")}

    def will_kaufen(self) -> bool:
        """Liegt das Ziel für heute so hoch, dass der Bot aus dem leeren Depot heraus kauft? Bis zur Schwelle der Taktik lässt er es."""
        z = self.zustand()
        return float((z.get("ziel") or {}).get(YAHOO) or 0.0) > float(z.get("schwelle") or 0.0)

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

    def warte(self, was: str, bedingung, sekunden: float, warum_nicht=lambda: "") -> bool:
        ende, beginn = time.monotonic() + sekunden, time.monotonic()
        while time.monotonic() < ende:
            try:
                if bedingung():
                    return self.pruefe(was, True, f"nach {time.monotonic() - beginn:.0f} s")
            except (OSError, sqlite3.Error, ValueError):
                pass
            time.sleep(2)
        return self.pruefe(was, False, f"nach {sekunden:.0f} s noch nicht{warum_nicht()}")

    def stimmt(self, was: str) -> bool:
        """1. Journal = Stücke, die dem Bot wirklich gehören. Bis zu 60 Sekunden Geduld, die Anzeige beim Broker hinkt nach.
        2. Seit Beginn der Probe hat er genau so oft bestellt wie erwartet. Gezählt wird über die ganze Probe: Ein zweiter Kauf fällt so auf,
        egal ob er sofort nach einem Neustart, mitten in einer Störung oder erst später kommt."""
        for versuch in range(30):
            j, b = self.journal(), self.konto.bot[TITEL]
            if abs(j - b) < 1e-6:
                break
            time.sleep(2)
        n, soll = self.bestellt(), self.soll
        self.soll = n                                         # einmal gemeldet genügt, sonst stünde derselbe Fehler bei jedem weiteren Baustein
        return self.pruefe(was, abs(j - b) < 1e-6 and n == soll,
                           f"Journal {j:g}, Konto {b:g}, Mensch {self.konto.mensch[TITEL]:g}, Orders bisher {n}{'' if n == soll else f' statt {soll}'}")

    def orders(self, herkunft: str = "API") -> list[dict]:
        return [o for o in self.konto.orders if o["herkunft"] == herkunft]

    # ---- Bausteine
    def erster_kauf(self, geduld: float) -> None:
        self.warte("Programm läuft, Dashboard antwortet", lambda: self.status() == "RUNNING", 120)
        if not self.warte("Ziel für heute steht fest", lambda: YAHOO in (self.zustand().get("ziel") or {}), geduld):
            raise RuntimeError("ohne Ziel kein Kauf, und ohne Kauf ist der Rest der Probe sinnlos")
        ziel, grund = float(self.zustand()["ziel"][YAHOO]), self.zustand().get("grund")
        if not self.will_kaufen():
            raise NichtSpielbar(f"Die Taktik will heute nicht kaufen (Ziel {ziel:.1%}, {grund}).")
        self.soll += 1
        if not self.warte("erster Kauf ausgeführt", lambda: self.konto.bot[TITEL] > 0, geduld):
            raise RuntimeError("ohne Kauf ist der Rest der Probe sinnlos")
        self.stimmt("genau eine Order, Journal nach dem ersten Kauf")
        self.pruefe("Anteil trifft das Ziel", abs(self.anteil() - ziel) < 0.01, f"{self.anteil():.1%} gekauft, Ziel {ziel:.1%}, {grund}")
        self.dashboard()

    def kein_handel(self, sekunden: float, was: str) -> None:
        """So lange passiert nichts von außen. Erwartet: keine Order, und der Bot dreht weiter seine Runden. RUNNING allein genügt nicht: Das
        steht auch da, wenn der Bot-Thread hängt oder jeder Durchlauf scheitert."""
        beginn, _ = self.durchlauf()
        time.sleep(sekunden)

        def rund() -> bool:
            zeit, fehler = self.durchlauf()
            return zeit > beginn and not fehler and self.status() == "RUNNING"

        self.warte(f"{was}, neuer Durchlauf ohne Fehler", rund, self.runde_geduld,
                   lambda: ": Status {}, letzter Durchlauf {}, Fehler {}".format(self.status(), *(x or "keiner" for x in self.durchlauf())))
        self.stimmt("keine neue Order, Journal danach")

    def absturz(self, danach_s: float) -> None:
        self.sage("REGIE  Programm wird abgewürgt (wie Stromausfall)")
        n = self.starts
        self.abwuergen()
        self.warte("Programm ist von selbst wieder da", lambda: self.starts > n and self.status() == "RUNNING", 90)
        self.kein_handel(danach_s, "nach dem Neustart läuft er normal weiter")

    def pause_ueberlebt_absturz(self, danach_s: float = 90) -> None:
        self.sage("REGIE  Pause im Dashboard, dann wird das Programm abgewürgt")
        self.http("/api/pause", {})
        self.warte("Bot pausiert", lambda: self.status() == "PAUSED", 90)
        n = self.starts
        self.abwuergen()
        self.warte("nach dem Neustart immer noch pausiert", lambda: self.starts > n and self.status() == "PAUSED", 90)
        self.http("/api/resume", {})
        self.warte("Weiter gedrückt, Bot läuft", lambda: self.status() == "RUNNING", 90)
        self.kein_handel(danach_s, "nach der Pause läuft er normal weiter")

    def einstellungen_speichern(self) -> None:
        """Jemand drückt im Dashboard auf „Einstellungen speichern“, ohne etwas zu ändern. Gesendet wird genau das, was das Formular enthält.
        Kennt eine Auswahl den heutigen Wert nicht, schickt der Browser einen leeren: Dann ginge die Einstellung verloren."""
        vorher = self.http("/api/settings")
        felder = Formular(self.lade("/").decode("utf-8")).felder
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
        self.stimmt("Journal danach")

    def schlaf(self, sekunden: float, danach_s: float = 100) -> None:
        """Der Rechner schläft: Das Programm steht still und macht danach weiter, als wäre nichts gewesen. Seine Verbindungen sind dann alt."""
        self.sage(f"REGIE  Der Rechner schläft {sekunden:.0f} s")
        if WINDOWS:
            import psutil
            haupt = psutil.Process(self.prozess.pid)
            alle = [haupt, *haupt.children(recursive=True)]  # die venv startet das eigentliche Python als Kind
            halt, weiter = [p.suspend for p in alle], [p.resume for p in alle]
        else:
            halt, weiter = [lambda: self.prozess.send_signal(signal.SIGSTOP)], [lambda: self.prozess.send_signal(signal.SIGCONT)]
        try:
            for tu in halt:
                tu()
            time.sleep(sekunden)
        finally:                                              # auch bei Strg+C: Ein angehaltenes Programm bliebe sonst für immer stehen
            for tu in weiter:
                try:
                    tu()
                except Exception as exc:
                    self.sage(f"Aufwachen: {type(exc).__name__}: {exc}")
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
        self.soll += self.konto.bot[TITEL] > 0
        antwort = self.http("/api/kill", {"liquidate_all": False}, 240)
        self.pruefe("Kill-Switch antwortet", not antwort.get("errors"), f"nach {time.monotonic() - beginn:.0f} s, {antwort}")
        self.pruefe("alles vom Bot verkauft, nichts vom Menschen", self.konto.bot[TITEL] == 0 and self.konto.mensch[TITEL] == mensch,
                    f"Bot {self.konto.bot[TITEL]:g}, Mensch {self.konto.mensch[TITEL]:g} (vorher {mensch:g})")
        self.stimmt("genau ein Verkauf, Journal nach dem Kill-Switch")
        self.pruefe("Bot steht", self.status() == "STOPPED", self.status())

    def sauber_beenden(self) -> None:
        """Strg+C oder „Dienst gestoppt“. Schnell weg zu sein genügt nicht: Der Bot muss selbst sagen, dass keine Order mehr unterwegs ist."""
        def zaehle() -> int:
            return (self.daten / "konsole.log").read_text(encoding="utf-8", errors="replace").count(AUFGERAEUMT)

        vorher, dauer = zaehle(), self.beenden()
        gesagt = zaehle() > vorher
        self.pruefe("sauber beendet", dauer < 80 and gesagt, f"nach {dauer:.0f} s{'' if gesagt else f', im Log fehlt „{AUFGERAEUMT}“'}")

    def sauber_beenden_und_neu(self, soll: str, naechster_tag: bool = False) -> None:
        self.sage("REGIE  Programm sauber beenden und neu starten")
        self.sauber_beenden()
        if naechster_tag:
            self.tag += 1
            self.versatz = self.spieltage[self.tag].timestamp() - time.time()
            self.sage("REGIE  Das Programm war über Nacht aus, jetzt ist der nächste Handelstag")
        n = len(self.meldungen())
        self.starten()
        self.warte(f"nach dem Neustart: {soll}", lambda: self.status() == soll, 120)
        time.sleep(5)
        neu = [m["title"] for m in self.meldungen(n)]
        if soll == "STOPPED":
            self.pruefe("Bot bleibt aus und sagt es", any("bleibt nach dem Neustart aus" in t for t in neu), str(neu))

    def _uhr_aufschreiben(self) -> None:
        """Hier liest der Bot, wie weit seine Uhr vorgeht. Erst daneben, dann tauschen: Er liest zweimal in der Sekunde."""
        neu = self.ordner / "uhr.neu"
        neu.write_text(str(self.versatz), encoding="ascii")
        for _ in range(50):
            try:
                neu.replace(self.ordner / "uhr.txt")
                return
            except PermissionError:                           # Windows: Der Bot hat die Datei gerade offen
                time.sleep(0.05)

    def ueber_nacht(self) -> None:
        """Der Bot läuft durch, wie auf dem Server: Nur seine Uhr springt auf den nächsten Handelstag."""
        self.tag += 1
        self.versatz = self.spieltage[self.tag].timestamp() - time.time()
        self._uhr_aufschreiben()
        self.sage("REGIE  Der Bot lief über Nacht durch, jetzt ist der nächste Handelstag")

    def pruefprogramm(self) -> int:
        """server/uebung_status.py. Danach entscheidet der Server, ob die neue Fassung bleibt oder die alte zurückkommt: 0 = sie arbeitet."""
        return subprocess.run([self.python, "-W", "ignore", "server/uebung_status.py", "0"], cwd=self.bot_ordner, env=self._umgebung(),
                              capture_output=True, timeout=60).returncode

    def wechsel(self, stand: str, soll: str = "RUNNING", sekunden: float = 75) -> None:
        """Wie „aktualisieren“ auf dem Server (server/uebungsbot.sh): Bot sauber beenden, eine andere Fassung in denselben Ordner, wieder starten.
        Danach ist alles wie vorher, und keine Order ging hinaus. Neue Einstellungen darf eine Fassung mitbringen, sie stehen nur im Bericht."""
        vorher = self.bild()
        self.sauber_beenden()
        name = self._auspacken(stand)
        self.sage(f"REGIE  Im Ordner liegt jetzt {name}")
        self.starten()
        self.warte(f"{name} läuft, Status {soll}", lambda: self.status() == soll, 120)
        if soll == "RUNNING":
            if not self.versatz:                              # das Programm vergleicht mit der echten Uhr
                self.warte("das Prüfprogramm des Servers meldet, dass sie arbeitet", lambda: self.pruefprogramm() == 0, 180)
            self.kein_handel(sekunden, f"{name} läuft normal weiter")
            if sekunden > 180:                                # nicht nur am Anfang: Ein Bot kann auch nach Minuten noch stehen bleiben
                self.kein_handel(0, f"{name} dreht auch nach {sekunden:.0f} Sekunden noch Runden")
        else:
            time.sleep(sekunden)
            self.pruefe(f"{name} bleibt aus", self.status() == soll, self.status())
            self.stimmt("keine neue Order, Journal danach")
        nachher = self.bild()
        alt, neu, hoch = vorher["Einstellungen"], nachher["Einstellungen"], "Höchststand für den Not-Aus"
        nachher["Einstellungen"] = {**alt, **{k: v for k, v in neu.items() if k in alt}}
        if (vorher[hoch] or 0) < (nachher[hoch] or 0) <= self.gesamt() * 1.005:
            nachher[hoch] = vorher[hoch]                      # steigen darf er mit dem Kurs, aber nicht über das hinaus, was im Konto ist
        anders = [f"{was}: {vorher[was]} -> {nachher[was]}" for was in vorher if vorher[was] != nachher[was]]
        nur_eine = ", ".join(sorted({*alt} ^ {*neu}))
        self.pruefe("nach dem Wechsel ist alles wie vorher", not anders, ", ".join(anders) or (nur_eine and f"Einstellungen, die nur eine Fassung kennt: {nur_eine}"))
        self.dashboard()

    def eingestellt(self) -> dict:
        return json.loads((self.bot_ordner / "settings.local.json").read_text(encoding="utf-8"))

    def einstellen(self, **werte) -> None:
        """Wie der Fahrplan auf dem Server: in settings.local.json. Das Dashboard nimmt Einsatz und Taktik mit Absicht nicht an."""
        neu = self.bot_ordner / "settings.neu"                # erst daneben, dann tauschen: Der Bot liest gerade mit
        neu.write_text(json.dumps(self.eingestellt() | werte, indent=2), encoding="utf-8")
        neu.replace(self.bot_ordner / "settings.local.json")

    def stelle_einsatz(self, prozent: float) -> None:
        self.sage(f"REGIE  Der Einsatz wird auf {prozent:g} % gestellt")
        self.einstellen(etf_einsatz_pct=prozent)

    def weniger_einsatz(self, prozent: float) -> None:
        """Der Einsatz sinkt. Am nächsten Handelstag verkauft der Bot so viel, dass der Anteil wieder zum Ziel passt. So beginnt auch der
        Übungslauf auf dem Server. Will die Taktik gar nichts mehr halten, verkauft er alles."""
        self.stelle_einsatz(prozent)
        vorher = self.anteil()                                # vor dem Tageswechsel: Der Bot verkauft manchmal schon sechs Sekunden danach
        self.ueber_nacht()                                    # ohne Neustart: So stellt auch der Fahrplan auf dem Server um
        gilt = self.http("/api/settings").get("etf_einsatz_pct")
        self.pruefe("der neue Einsatz gilt", gilt == prozent, f"{gilt} %")
        heute = f"{dt.datetime.fromtimestamp(self.uhr(), BERLIN):%Y-%m-%d}"

        def ziel_von_heute() -> float | None:
            z = self.zustand()
            return (z.get("ziel") or {}).get(YAHOO) if z.get("tag") == heute else None

        if not self.warte("Ziel für den neuen Tag steht fest", lambda: ziel_von_heute() is not None, ZIEL_GEDULD):
            raise RuntimeError("ohne neues Ziel gibt es nichts zu vergleichen")
        ziel, richtig = ziel_von_heute(), self.rechne_ziel(prozent)
        self.pruefe("das Ziel stimmt, die Regie hat nachgerechnet", abs(ziel - richtig) < 0.001, f"{ziel:.2%}, gerechnet {richtig:.2%}")
        self.alte_formel(prozent, richtig)
        if ziel and vorher - ziel <= float(self.zustand().get("schwelle") or 0.0):
            self.auslassen(f"der Verkauf nach dem Senken des Einsatzes ({vorher:.1%} liegen nah genug am neuen Ziel {ziel:.1%})")
        else:
            self.soll += 1
            self.warte("für heute fertig", lambda: self.zustand().get("erledigt"), 300)
            self.pruefe(f"{'ein Teil' if ziel else 'alles'} ist verkauft, der Anteil trifft das neue Ziel",
                        abs(self.anteil() - ziel) < 0.003 and (ziel > 0 or self.konto.bot[TITEL] == 0),
                        f"vorher {vorher:.2%}, jetzt {self.anteil():.2%}, Ziel {ziel:.2%}")
        self.stimmt("Orders und Journal danach")

    def mehr_einsatz(self, prozent: float) -> None:
        """Der Tag nach dem Kill-Switch: Der Einsatz ist wieder höher, und jemand drückt auf Start. Der Bot kauft genau einmal, bis zum Ziel."""
        self.stelle_einsatz(prozent)
        self.sauber_beenden_und_neu("STOPPED", naechster_tag=True)
        self.wieder_an(120, kauf=True)
        richtig = self.rechne_ziel(prozent)
        self.pruefe("der Kauf trifft das Ziel, die Regie hat nachgerechnet", abs(self.anteil() - richtig) < 0.005,
                    f"{self.anteil():.2%} gekauft, gerechnet {richtig:.2%}")
        self.alte_formel(prozent, richtig)

    def preise_stimmen(self) -> None:
        """Im Journal stehen die Preise, zu denen das Konto wirklich gehandelt hat. Verglichen wird, was alle Käufe und alle Verkäufe zusammen
        gekostet und gebracht haben. Nur für Läufe, die mit einem leeren Journal anfangen."""
        kauf, verkauf = self._im_journal("""SELECT COALESCE(SUM(quantity * entry_price), 0),
                                                   COALESCE(SUM(CASE WHEN status = 'closed' THEN quantity * exit_price END), 0) FROM trades""")[0]
        gekauft, verkauft = (sum(o["voll"] * o["kurs"] for o in self.orders() if o["status"] == "FILLED" and (o["menge"] > 0) == k) for k in (True, False))
        self.pruefe("Preise im Journal sind die aus dem Konto", abs(kauf - gekauft) <= 0.002 * gekauft and abs(verkauf - verkauft) <= 0.002 * verkauft,
                    f"Käufe {kauf:.2f} gegen {gekauft:.2f}, Verkäufe {verkauf:.2f} gegen {verkauft:.2f}")

    def wieder_an(self, sekunden: float, kauf: bool, antwort_weg: bool = False, absturz: bool = False) -> None:
        """Start im Dashboard. kauf: Heute ist noch nichts gehandelt, also genau ein Kauf. Sonst keiner, der nächste kommt erst morgen.
        antwort_weg: Die Order kommt an, aber die Antwort geht verloren. absturz: Das Programm stirbt, während es auf die Antwort wartet.
        In beiden Fällen muss der Bot die Order wiederfinden und darf nicht noch einmal kaufen."""
        self.sage("REGIE  Start im Dashboard" + (", die Antwort auf die nächste Order geht verloren" if antwort_weg else "")
                  + (", mitten in der nächsten Order wird das Programm abgewürgt" if absturz else ""))
        vorher, n = self.bestellt(), self.starts
        if antwort_weg or absturz:
            self.konto.stoere("antwort_weg" if antwort_weg else "antwort_spaet", sekunden)
        self.http("/api/start", {})
        self.warte("Bot läuft wieder", lambda: self.status() == "RUNNING", 60)
        if absturz:
            ende = time.monotonic() + sekunden
            while self.bestellt() == vorher and time.monotonic() < ende:
                time.sleep(0.05)
            if self.bestellt() > vorher:
                time.sleep(1)                                 # Die Order ist angekommen, der Bot wartet noch auf die Antwort
                self.sage("REGIE  Die Order ist unterwegs, das Programm wird abgewürgt")
                self.abwuergen()
                self.warte("Programm ist von selbst wieder da", lambda: self.starts > n and self.status() == "RUNNING", 90)
        time.sleep(sekunden)
        if kauf and not self.will_kaufen():
            self.auslassen(f"der Kauf an diesem Tag, die Taktik wollte nicht ({self.zustand().get('grund')})")
            kauf = False
        self.soll += int(kauf)
        neu = self.bestellt() - vorher
        self.pruefe("genau ein Kauf" if kauf else "kein Kauf", neu == int(kauf),
                    f"{neu} Orders, für heute {'fertig' if self.zustand().get('erledigt') else 'nicht fertig'}")
        self.stimmt("Journal danach")

    def auslassen(self, was: str) -> None:
        self.ausgelassen += (was,)
        self.sage(f"AUS    nicht geprüft: {was}")

    def feierabend(self) -> None:
        self.dashboard()
        self.sauber_beenden()
        self.stimmt("Journal am Ende")

    # ---- Pläne
    def plan_kurz(self) -> None:
        """Bis zu drei Handelstage. Am ersten kommen die Störungen, an den anderen geht beim Kauf etwas schief."""
        self.starten()
        self.erster_kauf(ZIEL_GEDULD)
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
        for stoerung, was in (("absturz", "Programm mitten im Kauf abgewürgt"), ("antwort_weg", "Antwort auf den Kauf geht verloren")):
            if self.tag + 1 >= len(self.spieltage):
                self.auslassen(f"{was} (dafür fehlt ein Handelstag, an dem die Taktik kaufen will)")
                continue
            self.kill()
            self.sauber_beenden_und_neu("STOPPED", naechster_tag=True)
            self.wieder_an(240, kauf=True, **{stoerung: True})
        self.sauber_beenden_und_neu("RUNNING")
        self.kein_handel(150, "nach dem Neustart läuft er normal weiter")
        self.kill()
        self.sauber_beenden_und_neu("STOPPED")
        self.wieder_an(150, kauf=False)
        self.feierabend()

    def plan_tag(self) -> None:
        """Ein Handelstag in echter Zeit. Zwischen den Störungen läuft er lange ungestört."""
        def bis(uhrzeit: str) -> None:
            ziel = dt.datetime.combine(dt.datetime.now(BERLIN).date(), dt.time.fromisoformat(uhrzeit), BERLIN).timestamp()
            while time.time() < ziel:
                time.sleep(min(30, max(0.5, ziel - time.time())))

        self.starten()
        self.warte("Programm läuft, Dashboard antwortet", lambda: self.status() == "RUNNING", 120)
        bis("09:14")
        self.pruefe("vor 9:15 Uhr kein Handel", not self.bestellt(), f"{self.bestellt()} Orders")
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
        bis("17:40" if self.a.bis_abend else "14:10")
        self.kein_handel(120, "am Abend läuft er noch")
        self.feierabend()

    def plan_umstieg(self) -> None:
        """Ein Update wie auf dem Server: Der Bot hält Stücke und bekommt eine neue Fassung. Dann zurück auf die alte (das macht das Skript auf dem
        Server von selbst, wenn die neue nicht läuft) und wieder vor. Mit einer Kopie der echten Daten bleibt es dabei, denn an einem Tag, der schon
        gehandelt ist, gibt es nichts zu handeln. Sonst folgen drei Handelstage mit der neuen Fassung: weniger Einsatz und Kill-Switch, am Tag
        danach Start und Kauf, zum Schluss der nächste echte Handelstag, vorab durchgespielt."""
        alt, neu = self.a.von, self.a.stand
        self.starten()
        if self.a.daten:
            self.warte("Programm läuft, Dashboard antwortet", lambda: self.status() == "RUNNING", 120)
            self.kein_handel(75, "die alte Fassung läuft mit der Kopie der Daten")
        else:
            self.erster_kauf(ZIEL_GEDULD)
        self.wechsel(neu, sekunden=240)                       # beim ersten Mal lange hinsehen: Manches zeigt sich erst nach Minuten
        self.wechsel(alt)
        self.wechsel(neu)
        if not self.a.daten:
            if self.tag + 1 < len(self.spieltage):
                self.weniger_einsatz(10)
                self.wechsel(alt)                             # auch einen Tag später muss der Rückweg noch gehen
                self.wechsel(neu)
            else:
                self.auslassen("ein Verkauf mit der neuen Fassung (dafür fehlt ein zweiter Tag, an dem die Taktik kaufen will)")
            self.kill()
            self.wechsel(alt, "STOPPED", 20)
            self.wechsel(neu, "STOPPED", 20)
            if self.tag + 1 < len(self.spieltage):
                if self._kennt(neu, ERSATZTAKTIK):            # wie im Fahrplan „halten“: an diesem Tag die Ersatztaktik, danach wieder die echte
                    self.sage(f"REGIE  Die Taktik wird auf {ERSATZTAKTIK} gestellt")
                    self.einstellen(etf_taktik=ERSATZTAKTIK)
                self.mehr_einsatz(50)
            else:
                self.auslassen("ein Kauf mit der neuen Fassung (dafür fehlt ein dritter Tag, an dem die Taktik kaufen will)")
            if not self.morgen or not self.konto.bot[TITEL]:
                self.sage("HINWEIS den nächsten echten Handelstag spielt die Probe diesmal nicht vor: " + (
                    "Der Bot hält gerade nichts" if self.morgen else
                    "Seine Schlusskurse stehen noch nicht fest (an Handelstagen erst ab 22:15 Uhr), oder bei Yahoo fehlt ein Tag"))
                if self.hinweis:                              # bis hierher galt nur die Ersatztaktik
                    self.auslassen(f"die eigentliche Taktik {EINSTELLUNGEN['etf_taktik']} (sie kommt erst am nächsten echten Handelstag dran)")
            else:
                self.spieltage.append(self.morgen)
                self.sage(f"REGIE  Jetzt kommt der nächste echte Handelstag, {self.morgen:%d.%m.%Y}")
                self.einstellen(etf_taktik=EINSTELLUNGEN["etf_taktik"])      # falls bis hierher die Ersatztaktik galt
                self.weniger_einsatz(10)
                self.kein_handel(75, "nach diesem Tag läuft er normal weiter")
            self.preise_stimmen()
        self.feierabend()

    # ---- Schluss
    def abschluss(self) -> int:
        self.soll_laufen = False
        if self.prozess is not None and self.prozess.poll() is None:
            self.prozess.kill()
        log = (self.daten / "bot.log").read_text(encoding="utf-8", errors="replace") if (self.daten / "bot.log").exists() else ""
        ausnahmen = log.count("Traceback (most recent call last)")
        spanne = max(time.monotonic() - self.beginn, 1.0) / 60
        urteil = f"{self.fehler} Prüfungen mit Fehler" if self.fehler else f"Heute nicht spielbar: {self.nicht_spielbar}" if self.nicht_spielbar else "Alles in Ordnung"
        urteil += f". Nicht geprüft: {'; '.join(self.ausgelassen)}" if self.ausgelassen else ""
        z = [f"# Generalprobe, Plan {self.a.plan}", "", f"Bot-Stand `{self.stand}`, {self.starts} Programmstarts, {spanne:.0f} Minuten, "
             f"Uhr des Bots {self.versatz / 3600:+.1f} h, Startgeld {self.a.bar:.0f} € (nachgebaut), Kurs von {YAHOO} {self.kurs.wert:.2f} €.", "",
             f"**{urteil}**", "", "| Zeit | Ereignis |", "|---|---|"]
        z += [f"| {t} |" for t in self.zeilen]
        z += ["", "## Meldungen des Bots", *[f"- {m['title']}: {m['message']}" for m in self.meldungen()],
              "", "## Anfragen an Trading 212", *[f"- {k}: {n} ({n / spanne:.1f} je Minute)" + (f", davon {self.konto.zu_oft[k]} zu früh (429)" if self.konto.zu_oft[k] else "")
                                                  for k, n in self.konto.aufrufe.most_common()],
              "", f"Tracebacks im Log: {ausnahmen}"]
        (self.ordner / "bericht.md").write_text("\n".join(z) + "\n", encoding="utf-8")
        print(f"\n{urteil.rstrip('.')}. Bericht: {self.ordner / 'bericht.md'}", flush=True)
        return 1 if self.fehler else 2 if self.nicht_spielbar else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stand", default="HEAD", help="Commit oder Branch des Bots, der geprüft wird")
    ap.add_argument("--plan", choices=("kurz", "tag", "umstieg"), default="kurz")
    ap.add_argument("--von", default="", help="Plan umstieg: der Stand, der bisher läuft. --stand ist der neue")
    ap.add_argument("--daten", default="", help="Plan umstieg: Kopie von data/ des echten Übungs-Bots, mit der es losgeht")
    ap.add_argument("--bar", type=float, default=1000.0, help="Startgeld im nachgebauten Konto")
    ap.add_argument("--port", type=int, default=8020, help="Port für das Dashboard des Probe-Bots")
    ap.add_argument("--python", default=sys.executable, help="Python-Umgebung für den Bot, am besten dieselbe wie im Einsatz")
    ap.add_argument("--ziel", default="", help="Ordner für das Ergebnis")
    ap.add_argument("--bis-abend", action="store_true", help="Plan tag: bis nach Handelsschluss laufen lassen")
    ap.add_argument("--ab", default="", help="Uhrzeit, zu der es losgeht, zum Beispiel 08:50 (ist sie heute vorbei: morgen)")
    a = ap.parse_args()
    if (a.plan == "umstieg") != bool(a.von) or (a.daten and not a.von):
        ap.error("--plan umstieg und --von gehören zusammen, --daten geht nur damit")
    p = Probe(a)
    if a.von:
        p.stand += f" -> {kurzer_name(a.stand)}"
    p.beginn = time.monotonic()
    p.sage(f"Generalprobe {p.stand}, Plan {p.a.plan}, Uhr des Bots {p.versatz / 3600:+.1f} h, Kurs {p.kurs.wert:.2f}")
    if p.hinweis:
        p.sage(f"HINWEIS {p.hinweis}")
    try:
        if p.nicht_spielbar:
            raise NichtSpielbar(p.nicht_spielbar)
        getattr(p, f"plan_{p.a.plan}")()
    except NichtSpielbar as exc:
        p.nicht_spielbar = str(exc)
        p.sage(f"AUS    {exc}")
    except (KeyboardInterrupt, Exception) as exc:
        p.pruefe("Ablauf", False, f"abgebrochen: {type(exc).__name__}: {exc}")
    return p.abschluss()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
