"""Nachgebautes Trading 212 als richtiger Server auf diesem Rechner (nur 127.0.0.1), für die Generalprobe.

Er antwortet so, wie es an der echten Schnittstelle gemessen ist (gemeinsam/wissen/architektur.md): dieselben Felder, dieselben
Fehlertexte, dieselben Grenzen für Aufrufe (HTTP 429 mit x-ratelimit-reset). Depot und Historie hinken ein paar Sekunden nach.
Es gibt kein echtes Konto dahinter, und kein Schlüssel wird gebraucht. Er führt Buch, wem jedes Stück gehört: dem Bot oder einem Menschen.

Die Regie (__main__.py) kann ihn stören (stoere) und einen Menschen handeln lassen (mensch_handelt)."""
from __future__ import annotations

import datetime as dt
import json
import socket
import threading
import time
from collections import Counter
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
TITEL = {"SXRVd_EQ": ("IE00B53SZB19", "iShares Nasdaq 100 (Acc)", 5), "SXR8d_EQ": ("IE00B5BMR087", "iShares Core S&P 500 (Acc)", 4)}
# (so viele Aufrufe, in so vielen Sekunden). Gemessen oder aus der Doku von Trading 212.
GRENZEN = {"GET /equity/account/cash": (1, 2), "GET /equity/account/info": (1, 30), "GET /equity/account/summary": (1, 5),
           "GET /equity/portfolio": (1, 5), "GET /equity/positions": (1, 1), "GET /equity/orders": (1, 5),
           "GET /equity/history/orders": (20, 60), "GET /equity/metadata/instruments": (1, 50), "POST /equity/orders/market": (50, 60),
           "POST /equity/orders/stop": (1, 2), "POST /equity/orders/limit": (1, 2), "DELETE /equity/orders": (50, 60)}
OFFEN = ("NEW", "PARTIALLY_FILLED")


class Ablehnung(Exception):
    def __init__(self, code: int, art: str, text: str):
        super().__init__(text)
        self.code, self.inhalt = code, {"type": f"/api-errors/{art}", "title": art, "status": code, "detail": text}


class Konto:
    """Ein Konto in Euro. Alle Zugriffe laufen über eine Sperre, weil der Server jede Anfrage in einem eigenen Thread beantwortet."""

    def __init__(self, bar: float, kurs, uhr=time.time, boerse_offen=lambda t: True, verzug_depot: float = 2.0, verzug_historie: float = 4.0):
        self.kurs, self.uhr, self.boerse_offen = kurs, uhr, boerse_offen      # kurs(Titel) -> Preis, uhr() -> Sekunden, boerse_offen(Zeit)
        self.verzug = {"depot": verzug_depot, "historie": verzug_historie}
        self.schloss = threading.RLock()
        self.bar, self.orders, self.nr = float(bar), [], 41_000_000_000
        self.bot, self.mensch, self.einstand = Counter(), Counter(), {}
        self.staende = [(-1e18, {}, float(bar))]                              # (Zeit, {Titel: (Stück, Einstand)}, Bargeld) nach jeder Buchung
        self.aufrufe, self.zuletzt, self.zu_oft = Counter(), {}, Counter()
        self.stoerung, self.stoerung_bis = "", 0.0
        self.laengste = 0.0
        self._ende = threading.Event()
        threading.Thread(target=self._takt, name="boerse", daemon=True).start()

    # ---- was die Regie benutzt
    def stoere(self, art: str, sekunden: float) -> None:
        """art: 502 | haengt (keine Antwort, bis der Bot aufgibt) | abriss (Verbindung bricht ab) | leer (Depot kommt leer an) |
        antwort_weg (Orders kommen an, die Antwort geht verloren) | antwort_spaet (Orders kommen an, die Antwort dauert 10 Sekunden)"""
        self.stoerung, self.stoerung_bis = art, time.monotonic() + sekunden

    def _gestoert(self) -> str:
        return self.stoerung if time.monotonic() < self.stoerung_bis else ""

    def mensch_handelt(self, titel: str, stueck: float) -> None:
        """Ein Mensch kauft (+) oder verkauft (-) in der App. Verkauft er mehr, als ihm gehört, gehen Stücke des Bots weg."""
        with self.schloss:
            o = self._neue_order(titel, stueck, "MARKET", "IOS")
            self._ausfuehren(o)

    def schliessen(self) -> None:
        self._ende.set()

    # ---- Buch
    def _neue_order(self, titel: str, menge: float, art: str, herkunft: str, preis=None) -> dict:
        self.nr += 1
        o = dict(id=self.nr, titel=titel, menge=menge, art=art, herkunft=herkunft, preis=preis, status="NEW", voll=0.0, kurs=None,
                 erstellt=self.uhr(), faellig=time.monotonic() + 0.4 + (self.nr % 5) * 0.5, fertig=None)
        self.orders.append(o)
        return o

    def _ausfuehren(self, o: dict) -> None:
        kauf, stueck = o["menge"] > 0, abs(o["menge"])
        kurs = round(self.kurs(o["titel"]) * (1.0005 if kauf else 0.9995), 2)
        besitz = self.bot[o["titel"]] + self.mensch[o["titel"]]
        if (kauf and stueck * kurs > self.bar + 1e-6) or (not kauf and stueck > besitz + 1e-9):
            o["status"], o["fertig"] = "REJECTED", time.monotonic()
            return
        meins, andere = (self.bot, self.mensch) if o["herkunft"] == "API" else (self.mensch, self.bot)
        if kauf:
            self.einstand[o["titel"]] = (besitz * self.einstand.get(o["titel"], 0.0) + stueck * kurs) / (besitz + stueck)
            meins[o["titel"]] = round(meins[o["titel"]] + stueck, 9)
        else:
            von_mir = min(stueck, meins[o["titel"]])
            meins[o["titel"]] = round(meins[o["titel"]] - von_mir, 9)
            andere[o["titel"]] = round(andere[o["titel"]] - (stueck - von_mir), 9)
        self.bar -= o["menge"] * kurs
        o.update(status="FILLED", voll=stueck, kurs=kurs, fertig=time.monotonic(), bargeld=-o["menge"] * kurs)
        depot = {t: (round(self.bot[t] + self.mensch[t], 9), self.einstand.get(t, 0.0)) for t in {*self.bot, *self.mensch}}
        self.staende.append((time.monotonic(), depot, self.bar))

    def _takt(self) -> None:
        """Die Börse: führt fällige Orders aus, solange sie offen ist, und löst Stops aus."""
        while not self._ende.wait(0.2):
            with self.schloss:
                if not self.boerse_offen(self.uhr()):
                    continue
                for o in [o for o in self.orders if o["status"] in OFFEN and time.monotonic() >= o["faellig"]]:
                    if o["art"] == "MARKET" or (o["art"] == "STOP" and self.kurs(o["titel"]) <= o["preis"]):
                        self._ausfuehren(o)

    def _gezeigt(self) -> tuple[dict, float]:
        """Depot und Bargeld, so wie Trading 212 sie gerade anzeigt: ein paar Sekunden alt."""
        grenze = time.monotonic() - self.verzug["depot"]
        return next((d, b) for t, d, b in reversed(self.staende) if t <= grenze)

    def _als_json(self, o: dict, historie: bool = False) -> dict:
        zeit = dt.datetime.fromtimestamp(o["erstellt"], dt.timezone.utc)
        zeit = zeit.strftime("%Y-%m-%dT%H:%M:%S.000Z") if historie else zeit.astimezone(BERLIN).isoformat(timespec="milliseconds")
        vz = 1 if o["menge"] > 0 else -1
        isin, name, _ = TITEL.get(o["titel"], ("", o["titel"], 2))
        d = {"id": o["id"], "ticker": o["titel"], "type": o["art"], "status": o["status"], "strategy": "QUANTITY", "quantity": o["menge"],
             "filledQuantity": vz * o["voll"] if historie else o["voll"], "side": "BUY" if vz > 0 else "SELL", "createdAt": zeit, "currency": "EUR",
             "extendedHours": False, "initiatedFrom": o["herkunft"], "instrument": {"ticker": o["titel"], "name": name, "isin": isin, "currency": "EUR"}}
        if o["art"] == "STOP":
            d.update(stopPrice=o["preis"], timeValidity="GOOD_TILL_CANCEL")
        return d

    # ---- Schnittstelle
    def get(self, pfad: str, frage: dict) -> object:
        depot, bar = self._gezeigt()
        wert = sum(q * self.kurs(t) for t, (q, _) in depot.items() if q > 0)
        einsatz = sum(q * e for q, e in depot.values() if q > 0)
        gesperrt = sum((o["menge"] - o["voll"]) * self.kurs(o["titel"]) for o in self.orders if o["status"] in OFFEN and o["menge"] > 0)
        if pfad == "/equity/account/cash":
            return {"free": round(max(bar - gesperrt, 0.0), 2), "total": round(bar + wert, 2), "invested": round(einsatz, 2), "ppl": round(wert - einsatz, 2),
                    "result": 0.0, "blocked": round(gesperrt, 2), "pieCash": 0.0}
        if pfad == "/equity/account/info":
            return {"currencyCode": "EUR", "id": 4711}
        if pfad == "/equity/portfolio":
            if self._gestoert() == "leer":
                return []
            return [{"ticker": t, "quantity": q, "averagePrice": round(e, 4), "currentPrice": self.kurs(t), "ppl": round(q * (self.kurs(t) - e), 2),
                     "fxPpl": None, "initialFillDate": "2027-01-04T09:16:00.000+02:00", "frontend": "API", "maxBuy": 1e4, "maxSell": q, "pieQuantity": 0}
                    for t, (q, e) in depot.items() if q > 1e-9]
        if pfad == "/equity/orders":
            return [self._als_json(o) for o in self.orders if o["status"] in OFFEN]
        if pfad == "/equity/history/orders":
            grenze, anzahl = time.monotonic() - self.verzug["historie"], int(frage.get("limit", ["20"])[0])
            if anzahl > 50:
                raise Ablehnung(400, "bad-request", "limit must be at most 50")
            zeilen = []
            for o in sorted((o for o in self.orders if o["fertig"] is not None and o["fertig"] <= grenze), key=lambda o: -o["id"]):
                zeile = {"order": self._als_json(o, True)}
                if o["voll"]:
                    vz = 1 if o["menge"] > 0 else -1
                    zeile["fill"] = {"id": o["id"] * 10, "type": "TRADE", "price": o["kurs"], "quantity": vz * o["voll"], "filledAt": zeile["order"]["createdAt"],
                                     "tradingMethod": "TOTV", "walletImpact": {"currency": "EUR", "fxRate": 1, "netValue": round(abs(o["bargeld"]), 2), "taxes": []}}
                zeilen.append(zeile)
            return {"items": zeilen[:anzahl], "nextPagePath": None}
        if pfad == "/equity/metadata/instruments":
            return [{"ticker": t, "isin": i, "name": n, "shortName": t[:4], "type": "ETF", "currencyCode": "EUR", "maxOpenQuantity": 1e4,
                     "workingScheduleId": 166, "addedOn": "2020-01-01T00:00:00.000Z", "extendedHours": False} for t, (i, n, _) in TITEL.items()] + [
                {"ticker": f"X{n}_US_EQ", "isin": f"US{n:010d}", "name": f"Firma {n}", "type": "STOCK", "currencyCode": "USD", "maxOpenQuantity": 1e4}
                for n in range(17_000)]                     # so lang wie in echt (17.332 Titel), damit auch die Übertragung echt ist
        raise Ablehnung(404, "not-found", pfad)

    def post(self, pfad: str, b: dict) -> dict:
        titel, menge = str(b.get("ticker")), float(b.get("quantity") or 0.0)
        if titel not in TITEL:
            raise Ablehnung(400, "instrument-not-found", titel)
        stellen, kurs = TITEL[titel][2], self.kurs(titel)
        if round(menge, stellen) != menge:
            raise Ablehnung(400, "quantity-precision-mismatch", f"invalid quantity precision {stellen}")
        besitz = self.bot[titel] + self.mensch[titel]
        frei = besitz - sum(abs(o["menge"]) for o in self.orders if o["status"] in OFFEN and o["menge"] < 0 and o["titel"] == titel)
        if menge < 0 and -menge > frei + 1e-9:
            raise Ablehnung(400, "selling-equity-not-owned", f"Selling more equities than owned, owned: {frei:g}")
        if menge > 0 and menge * kurs < 1.0:
            raise Ablehnung(400, "min-quantity-exceeded", f"must trade at least {1 / kurs:.8f}")
        gesperrt = sum((o["menge"] - o["voll"]) * kurs for o in self.orders if o["status"] in OFFEN and o["menge"] > 0)
        if menge > 0 and menge * kurs > self.bar - gesperrt:
            raise Ablehnung(400, "insufficient-free-for-stocks-buy", "Insufficient free funds")
        art = pfad.rsplit("/", 1)[-1].upper()
        return self._als_json(self._neue_order(titel, menge, art, "API", b.get("stopPrice")))

    def delete(self, pfad: str) -> None:
        o = next((o for o in self.orders if str(o["id"]) == pfad.rsplit("/", 1)[-1] and o["status"] in OFFEN), None)
        if o is None:
            raise Ablehnung(404, "entity-not-found", "Order not found")
        o["status"], o["fertig"] = "CANCELLED", time.monotonic()

    def zu_viele(self, schluessel: str) -> float:
        """0.0 = Aufruf erlaubt. Sonst der Zeitpunkt, ab dem es wieder geht."""
        n, sekunden = GRENZEN.get(schluessel, (60, 60))
        jetzt = time.monotonic()
        frueher = [t for t in self.zuletzt.get(schluessel, []) if t > jetzt - sekunden]
        if len(frueher) >= n:
            self.zuletzt[schluessel] = frueher
            self.zu_oft[schluessel] += 1
            return self.uhr() + frueher[0] + sekunden - jetzt
        self.zuletzt[schluessel] = [*frueher, jetzt]
        return 0.0


class _Anfrage(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"                                             # Verbindungen bleiben offen, wie beim echten Server
    timeout = 60
    konto: Konto

    def log_message(self, *a):
        pass

    def _antworte(self, code: int, inhalt=None, kopf: dict | None = None) -> None:
        daten = b"" if inhalt is None else json.dumps(inhalt).encode()
        self.send_response_only(code)
        self.send_header("Date", formatdate(self.konto.uhr(), usegmt=True))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(daten)))
        for name, wert in (kopf or {}).items():
            self.send_header(name, str(wert))
        self.end_headers()
        self.wfile.write(daten)

    def _bearbeiten(self) -> None:
        k, teile, beginn = self.konto, urlsplit(self.path), time.monotonic()
        pfad = teile.path.replace("/api/v0", "", 1)
        laenge = int(self.headers.get("Content-Length") or 0)
        rumpf = self.rfile.read(laenge) if laenge else b""
        schluessel = f"{self.command} {'/equity/orders' if self.command == 'DELETE' else pfad}"
        with k.schloss:                                                       # Die Regie zählt damit, wie oft der Bot bestellt hat
            k.aufrufe[schluessel] += 1
        art = k._gestoert()
        if art == "haengt":
            time.sleep(20)                                                    # der Bot gibt nach 15 Sekunden auf
            self.close_connection = True
            return
        if art == "abriss":
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if art == "502":
            self._antworte(502, {"error": "Bad Gateway"})
            return
        if not str(self.headers.get("Authorization") or "").startswith("Basic "):
            self._antworte(401, {"error": "Unauthorized"})
            return
        ab = k.zu_viele(schluessel)
        if ab:
            self._antworte(429, None, {"x-ratelimit-reset": int(ab) + 1, "x-ratelimit-remaining": 0})
            return
        try:
            with k.schloss:
                if self.command == "GET":
                    antwort = (200, k.get(pfad, parse_qs(teile.query)))
                elif self.command == "POST":
                    antwort = (200, k.post(pfad, json.loads(rumpf)))
                else:
                    antwort = (200, k.delete(pfad))
        except Ablehnung as a:
            antwort = (a.code, a.inhalt)
        if art == "antwort_weg" and self.command == "POST":
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if art == "antwort_spaet" and self.command == "POST":
            time.sleep(10)                                                    # Zeit für die Regie, das Programm mitten in der Order abzuwürgen
        self._antworte(*antwort)
        k.laengste = max(k.laengste, time.monotonic() - beginn)

    def _sicher(self) -> None:
        try:
            self._bearbeiten()
        except (ConnectionError, TimeoutError, OSError):
            self.close_connection = True                                      # der Bot hat aufgelegt

    do_GET = do_POST = do_DELETE = _sicher


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass                                                                  # das Programm wurde abgewürgt, die Verbindung ist weg


def starte(konto: Konto, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Startet den Server auf 127.0.0.1. Rückgabe: Server und die Adresse, mit der der Bot ihn erreicht."""
    klasse = type("Anfrage", (_Anfrage,), {"konto": konto})
    server = _Server(("127.0.0.1", port), klasse)
    threading.Thread(target=server.serve_forever, name="nachbau-t212", daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/api/v0"
