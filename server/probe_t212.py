"""Trading 212 zum Üben: der Nachbau aus den Tests als echter HTTPS-Server auf diesem Rechner. Nur für server/probe.sh und server/probe_echt.sh.

Aufruf: python server/probe_t212.py ZERTIFIKAT SCHLUESSEL ADRESSE [zwei]
Der Bot merkt keinen Unterschied, denn auf dem Probe-Rechner zeigen demo.trading212.com und live.trading212.com auf ADRESSE.

Ohne „zwei“ gibt es ein Konto, und jeder Schlüssel passt. Mit „zwei“ gibt es das Übungskonto (demo) und das echte (live), jedes mit eigenem
Depot und eigenem Schlüssel. Dann lässt sich das echte über http://127.0.0.1:8099 steuern (siehe steuern), damit die Probe dort Menschen, einen
zweiten Bot und Störungen spielen kann.
"""
import base64
import http.server
import json
import pathlib
import ssl
import sys
import threading
from datetime import datetime
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
import httpx
import nachbau_t212 as nachbau

nachbau.Uhr.basis -= nachbau.Uhr.mono      # seine Uhr zeigt die echte Zeit. Sonst meldet der Bot, dass die Uhr des Rechners falsch geht
sperre = threading.Lock()


class Konto:
    """Ein Konto bei Trading 212 mit seinem Schlüssel. zugang None: Jeder Schlüssel passt."""

    def __init__(self, name: str = "", zugang: str | None = None):
        self.name, self.zugang = name, zugang and "Basic " + base64.b64encode(zugang.encode()).decode()
        self.neu()

    def neu(self) -> None:
        self.broker = nachbau.T212({"SXRVd_EQ": 1200.0, "TUI1d_EQ": 8.0})
        self.broker.cash = 5000.0
        self.antworten: dict[str, int] = {}      # Pfad oder "alles" -> HTTP-Code statt einer Antwort

    def fragen(self, anfrage: httpx.Request, anmeldung: str | None) -> httpx.Response:
        if not anmeldung or (self.zugang and anmeldung != self.zugang):
            return httpx.Response(401, text="")
        pfad = anfrage.url.path.replace("/api/v0", "")
        code = self.antworten.get(pfad) or self.antworten.get("alles")
        return httpx.Response(code, text="") if code else self.broker.handler(anfrage)


KONTEN = {"demo.trading212.com": Konto()}


def steuern(was: str, ticker: str = "SXRVd_EQ", stueck: str = "1", herkunft: str = "API", alter: str = "0", status: str = "FILLED",
            pfad: str = "alles", code: str = "") -> object:
    """Was am echten Konto passieren soll:
      neu                                         leeres Depot, keine Orders, keine Störung
      kauf?ticker=…&stueck=…                      Stücke liegen da, ohne dass man sieht, woher
      order?herkunft=…&alter=…&status=…           eine Order liegt in der Historie (FILLED) oder ist noch offen (NEW). alter: vor so vielen Sekunden.
                                                  herkunft: API, IOS oder leer (Trading 212 schreibt es nicht dazu). Das Depot ändert sie nicht
      stoerung?pfad=…&code=…                      auf diese Frage (oder auf alles) kommt nur ein Fehler. Ohne code ist die Störung vorbei
      boerse_zu                                   neue Orders bleiben liegen
      boerse_auf                                  was liegen blieb, wird jetzt ausgeführt, und neue Orders gleich
      depot                                       zeigt nur, was da ist"""
    konto = KONTEN["live.trading212.com"]
    broker = konto.broker
    if was == "neu":
        konto.neu()
    elif was == "kauf":
        geld = broker.cash
        broker.von_hand_kaufen(ticker, float(stueck))
        broker.cash = geld                  # sie lagen schon vorher da, bezahlt sind sie längst
    elif was == "order":
        broker.nid += 1
        broker.orders.append({"id": broker.nid, "ticker": ticker, "quantity": float(stueck), "type": "MARKET", "status": status, "side": "BUY",
                              "filledQuantity": float(stueck) if status == "FILLED" else 0.0, "limitPrice": None, "stopPrice": None,
                              "createdAt": nachbau.iso(nachbau.time.time() - float(alter)), "_herkunft": herkunft or None, "_kurs": broker.kurs[ticker]})
    elif was == "stoerung":
        konto.antworten[pfad] = int(code or 0)
    elif was == "boerse_zu":
        broker.fuellplan = lambda o: []
    elif was == "boerse_auf":
        broker.fuellplan = nachbau.T212({}).fuellplan
        for o in broker.offen():
            broker.fuelle(o, abs(o["quantity"]) - o["filledQuantity"])
    elif was != "depot":
        raise ValueError(was)
    return {"depot": {t: q for t, (q, _) in konto.broker.pos.items() if q}, "offen": len(konto.broker.offen()), "orders": len(konto.broker.posts)}


def uhr():
    """Der Nachbau hat eine eigene Uhr, die nur bei sleep() und bei jeder Anfrage weiterläuft. Hier folgt sie der echten."""
    while True:
        nachbau.ECHTES_SLEEP(1)
        with sperre:
            nachbau.Uhr.vor(max(0.0, datetime.now().timestamp() - nachbau.time.time()))


class Antwort(http.server.BaseHTTPRequestHandler):
    konto = Konto()

    def bearbeiten(self):
        laenge = int(self.headers.get("Content-Length") or 0)
        self.konto = KONTEN.get(self.headers.get("Host", ""), KONTEN["demo.trading212.com"])
        anfrage = httpx.Request(self.command, "https://demo.trading212.com" + self.path, content=self.rfile.read(laenge))
        with sperre:
            antwort = self.konto.fragen(anfrage, self.headers.get("Authorization"))
        self.send_response(antwort.status_code)
        for name, wert in antwort.headers.items():
            if name.lower().startswith(("content-type", "x-ratelimit")):
                self.send_header(name, wert)
        self.send_header("Content-Length", str(len(antwort.content)))
        self.end_headers()
        self.wfile.write(antwort.content)

    do_GET = do_POST = do_DELETE = bearbeiten

    def log_message(self, *a):
        print(*([self.konto.name] if self.konto.name else []), self.command, self.path.split("?")[0], a[2] if len(a) > 2 else "", flush=True)


class Steuerung(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ziel = urlsplit(self.path)
        with sperre:
            text = json.dumps(steuern(ziel.path.strip("/"), **dict(parse_qsl(ziel.query, keep_blank_values=True)))).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def log_message(self, *a):
        print("steuern", self.path, flush=True)


if __name__ == "__main__":
    if sys.argv[4:] == ["zwei"]:
        KONTEN.update({"demo.trading212.com": Konto("demo", "uebung-name:uebung-geheim"), "live.trading212.com": Konto("live", "echt-name:echt-geheim")})
        threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8099), Steuerung).serve_forever, daemon=True).start()
    threading.Thread(target=uhr, daemon=True).start()
    server = http.server.ThreadingHTTPServer((sys.argv[3], 443), Antwort)
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.load_cert_chain(sys.argv[1], sys.argv[2])
    server.socket = kontext.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
