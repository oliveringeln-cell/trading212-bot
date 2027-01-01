"""ntfy.sh zum Üben. Nur für tests/test_waechter.py, server/probe.sh und server/probe_echt.sh.

Aufruf: python server/probe_ntfy.py ZERTIFIKAT SCHLUESSEL ADRESSE UHR
Der Wächter merkt keinen Unterschied, denn auf dem Probe-Rechner zeigt ntfy.sh auf ADRESSE. In der Datei UHR steht, um wie viele Sekunden die
Uhr vorgeht. Dieselbe Datei liest der Wächter: So vergeht für beide eine Stunde in einem Augenblick.

Der Nachbau kann nur, was der Wächter und der Bot brauchen: eine Meldung gleich zustellen, eine planen, eine geplante ersetzen oder absagen.
Grenzen und Antworten sind dieselben wie beim echten (nachgelesen in dessen Code und dort ausprobiert am 2027-01-01).
Steuern lässt er sich über http://127.0.0.1:8098 (siehe steuern).
"""
import http.server
import json
import pathlib
import re
import ssl
import sys
import threading
import time
from collections import Counter
from urllib.parse import parse_qsl, urlsplit

AM_TAG = 250                               # so viele Meldungen nimmt ntfy.sh je Internet-Adresse am Tag an. Planen, ersetzen und absagen zählen je eine
PFAD = re.compile(r"/([-_A-Za-z0-9]{1,64})(?:/([-_A-Za-z0-9]{1,64}))?")       # Thema und Kennung


class Ntfy:
    """Der Dienst und ein Handy, das alle Themen abonniert hat. uhr() gibt die Zeit in Sekunden seit 1970."""

    def __init__(self, uhr):
        self.uhr = uhr
        self.neu()

    def neu(self) -> None:
        self.geplant: dict[tuple, dict] = {}         # (Thema, Kennung) -> Meldung, die noch kommt
        self.handy: list[dict] = []                  # alles, was geklingelt hat. „weg“: Der Absender hat die Meldung danach wieder gelöscht
        self.am_tag = Counter()                      # wie viele Anrufe mitgezählt haben, je Tag seit 1970
        self.stoerung, self.nummer = "", 0

    def zustellen(self) -> None:
        for platz, m in sorted(self.geplant.items(), key=lambda paar: paar[1]["time"]):
            if m["time"] <= self.uhr():
                self.handy.append(self.geplant.pop(platz))

    def heute(self) -> int:
        """So viele Anrufe haben heute gezählt. Der Tag beginnt bei ntfy um Mitternacht Weltzeit."""
        return self.am_tag[int(self.uhr() // 86400)]

    def beantworten(self, methode: str, pfad: str, kopf, text: str) -> tuple[int, object]:
        """(HTTP-Code, Antwort). Code 0: Es kommt keine Antwort.

        stoerung   eine Zahl: dieser Fehler statt einer Antwort     „stumm“: nichts geschieht, und keine Antwort
                   „verloren“: es geschieht, aber keine Antwort     „kaputt“: irgendeine Webseite     „sofort“: kann nicht mehr planen"""
        self.zustellen()
        ziel = PFAD.fullmatch(pfad.split("?")[0])
        if self.stoerung.isdigit():
            return int(self.stoerung), {"http": int(self.stoerung), "error": "Störung"}
        if self.stoerung == "stumm":
            return 0, None
        if self.stoerung == "kaputt":
            return 200, "<html>Bitte anmelden</html>"
        if not ziel or methode not in ("POST", "DELETE") or (methode == "DELETE" and not ziel[2]):
            return 404, {"code": 40401, "http": 404, "error": "page not found"}
        if self.heute() >= AM_TAG:
            return 429, {"code": 42908, "http": 429, "error": "limit reached: daily message quota reached"}
        spaeter = re.fullmatch(r"(\d+)s", kopf.get("In") or "0s")
        if not spaeter or (kopf.get("In") and not 10 <= int(spaeter[1]) <= 3 * 86400):
            return 400, {"code": 40005, "http": 400, "error": "invalid delay parameter"}
        self.am_tag[int(self.uhr() // 86400)] += 1
        self.nummer += 1
        thema, kennung = ziel[1], ziel[2] or f"nr{self.nummer}"
        self.geplant.pop((thema, kennung), None)      # eine geplante Meldung mit derselben Kennung ist damit weg
        m = {"id": f"nr{self.nummer}", "sequence_id": kennung, "time": int(self.uhr()), "topic": thema}
        if methode == "DELETE":
            m["event"] = "message_delete"
            for alte in self.handy:                   # war sie schon da, verschwindet sie vom Handy
                if (alte["topic"], alte["sequence_id"]) == (thema, kennung):
                    alte["weg"] = True
        else:
            m.update(event="message", message=text, priority=kopf.get("Priority") or "default")
            if kopf.get("In") and self.stoerung != "sofort":
                m["time"] += int(spaeter[1])
                self.geplant[thema, kennung] = m
            else:
                self.handy.append(m)
        return (0, None) if self.stoerung == "verloren" else (200, m)


def kurz(m: dict) -> str:
    """Eine Meldung des Wächters in einem Wort. Mit Sternchen: Sie ist wieder vom Handy verschwunden."""
    return {"Kein": "ALARM", "Der": "FEHLER", "Entwarnung:": "ENTWARNUNG"}.get(m["message"].split()[0], "ANDERES") + "*" * bool(m.get("weg"))


def steuern(ntfy: Ntfy, was: str, art: str = "", bot: str = "") -> str:
    """handy: was geklingelt hat, je Meldung ein Wort         alarm?bot=…: in so vielen Minuten klingelt sein Alarm, „-“ = es ist keiner gestellt
    stand: alles im Wortlaut         neu: alles vergessen         stoerung?art=…: siehe beantworten, ohne art ist sie vorbei"""
    if was == "neu":
        ntfy.neu()
    elif was == "stoerung":
        ntfy.stoerung = art
    ntfy.zustellen()
    minuten = {kennung: round((m["time"] - ntfy.uhr()) / 60) for (_, kennung), m in ntfy.geplant.items()}
    if was == "handy":
        return " ".join(map(kurz, ntfy.handy))
    if was == "alarm":
        return str(minuten.get(f"waechter-{bot}", "-"))
    return json.dumps({"handy": [m["message"] for m in ntfy.handy], "geplant": minuten, "heute": ntfy.heute(), "stoerung": ntfy.stoerung}, ensure_ascii=False)


def starten(zertifikat: str, schluessel: str, adresse: str, uhr_datei: str) -> None:
    ntfy, sperre = Ntfy(lambda: time.time() + float(pathlib.Path(uhr_datei).read_text())), threading.Lock()

    class Antwort(http.server.BaseHTTPRequestHandler):
        def bearbeiten(self):
            text = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
            with sperre:
                code, inhalt = ntfy.beantworten(self.command, self.path, self.headers, text)
            print(self.command, (PFAD.match(self.path) or [""] * 3)[2] or "", code, flush=True)      # ohne das Thema: Das ist wie ein Passwort
            if code:                                  # sonst macht er einfach die Leitung zu
                self.senden(code, inhalt if isinstance(inhalt, str) else json.dumps(inhalt))

        def senden(self, code: int, text: str):
            self.send_response(code)
            self.send_header("Content-Length", str(len(text.encode())))
            self.end_headers()
            self.wfile.write(text.encode())

        do_GET = do_POST = do_DELETE = bearbeiten

        def log_message(self, *_):
            pass

    class Steuerung(Antwort):
        def do_GET(self):
            ziel = urlsplit(self.path)
            with sperre:
                self.senden(200, steuern(ntfy, ziel.path.strip("/"), **dict(parse_qsl(ziel.query))))

    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8098), Steuerung).serve_forever, daemon=True).start()
    server = http.server.ThreadingHTTPServer((adresse, 443), Antwort)
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.load_cert_chain(zertifikat, schluessel)
    server.socket = kontext.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


if __name__ == "__main__":
    starten(*sys.argv[1:])
