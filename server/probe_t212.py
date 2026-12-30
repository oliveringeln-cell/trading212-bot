"""Trading 212 zum Üben: der Nachbau aus den Tests als echter HTTPS-Server auf diesem Rechner. Nur für server/probe.sh.

Aufruf: python server/probe_t212.py ZERTIFIKAT SCHLUESSEL ADRESSE
Der Bot merkt keinen Unterschied, denn auf dem Probe-Rechner zeigt demo.trading212.com auf ADRESSE.
"""
import http.server
import pathlib
import ssl
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
import httpx
import nachbau_t212 as nachbau

broker = nachbau.T212({"SXRVd_EQ": 1200.0})
broker.cash = 5000.0
nachbau.Uhr.basis -= nachbau.Uhr.mono      # seine Uhr zeigt die echte Zeit. Sonst meldet der Bot, dass die Uhr des Rechners falsch geht
sperre = threading.Lock()


def uhr():
    """Der Nachbau hat eine eigene Uhr, die nur bei sleep() weiterläuft. Hier läuft sie mit der echten mit."""
    while True:
        nachbau.ECHTES_SLEEP(1)
        with sperre:
            nachbau.Uhr.vor(1)


class Antwort(http.server.BaseHTTPRequestHandler):
    def bearbeiten(self):
        laenge = int(self.headers.get("Content-Length") or 0)
        anfrage = httpx.Request(self.command, "https://demo.trading212.com" + self.path, content=self.rfile.read(laenge))
        if not self.headers.get("Authorization"):
            antwort = httpx.Response(401, text="")
        else:
            with sperre:
                antwort = broker.handler(anfrage)
        self.send_response(antwort.status_code)
        for name, wert in antwort.headers.items():
            if name.lower().startswith(("content-type", "x-ratelimit")):
                self.send_header(name, wert)
        self.send_header("Content-Length", str(len(antwort.content)))
        self.end_headers()
        self.wfile.write(antwort.content)

    do_GET = do_POST = do_DELETE = bearbeiten

    def log_message(self, *a):
        print(self.command, self.path.split("?")[0], a[1] if len(a) > 1 else "", flush=True)


if __name__ == "__main__":
    threading.Thread(target=uhr, daemon=True).start()
    server = http.server.ThreadingHTTPServer((sys.argv[3], 443), Antwort)
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.load_cert_chain(sys.argv[1], sys.argv[2])
    server.socket = kontext.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
