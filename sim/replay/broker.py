"""Nachgebautes Trading 212 für den Replay.

Zwei Schichten:
  - ein kleiner Broker: EUR-Konto, Positionen, Market-/Limit-/Stop-Orders, Ausführung nur zu Handelszeiten,
    Spanne Geld/Brief, Kurslücken, Währungsgebühr, reservierte Stücke, Order-Historie
  - die HTTP-Schnittstelle davor (für httpx.MockTransport): gleiche Pfade und Feldnamen wie die echte API,
    mit Rate-Limits. So läuft auch der echte Trading212Client unverändert mit.

Am echten Übungskonto gemessen (2026-12-27): erlaubte Nachkommastellen, Mindestwert je Order, Fehlertexte, leere
Antwort beim Storno, Zeitformate, fehlende minTradeQuantity.
Annahmen, wo weder Messung noch Doku etwas sagen: Verkaufs-Stops lösen am Geldkurs aus und werden dann wie eine
Marktorder ausgeführt. Rate-Limits für Konto, Portfolio und Instrumente stehen so im Bot-Code.
Rutscher: Jede Ausführung ist 5 Basispunkte schlechter als Geld bzw. Brief. So liegen Verkäufe wie im echten Journal
im Mittel rund 6 Basispunkte unter dem Signalkurs (23 Verkäufe, gemeinsam/wissen/journal-abgleich-2026-12-27.md).

Titel in Euro (der ETF an Xetra) werden ohne Umrechnung und ohne Währungsgebühr gehandelt. Welche Währung ein Titel hat,
sagt das Feld `market` der Watchlist: „US“ heißt Dollar, alles andere Euro.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from dataclasses import dataclass, field, replace
from email.utils import formatdate
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import httpx

from sim.replay.kurse import UTC, Kurse

BASIS_URL = "https://replay.invalid/api/v0"      # .invalid kann es im Netz nie geben
RATEN = {                                        # (Aufrufe, Sekunden)
    "GET /equity/account/cash": (1, 2), "GET /equity/account/info": (1, 30), "GET /equity/portfolio": (1, 5),
    "GET /equity/metadata/instruments": (1, 50), "GET /equity/orders": (1, 5), "GET /equity/orders/id": (1, 1),
    "GET /equity/history/orders": (20, 60),
    "POST /equity/orders/market": (50, 60), "POST /equity/orders/limit": (1, 2), "POST /equity/orders/stop": (1, 2),
    "DELETE /equity/orders": (50, 60),
}
STELLEN = {"SXRVd_EQ": 5, "XNASd_EQ": 3, "AAPL_US_EQ": 4}      # erlaubte Nachkommastellen der Stückzahl
STELLEN_SONST = 4
# Der ETF des ETF-Modus, so wie ihn das Verzeichnis von Trading 212 nennt. Er steht nicht in der Watchlist des Bots.
ETF = {"t212_ticker": "SXRVd_EQ", "yf_symbol": "SXRV.DE", "name": "iShares Nasdaq 100 (Acc)", "market": "XETRA",
       "isin": "IE00B53SZB19", "type": "ETF"}
KEINE_ISIN = "US0000000000"
MINDESTWERT = 1.0                                # EUR je Order
SOFIA = ZoneInfo("Europe/Sofia")                 # Antworten auf Orders tragen die Ortszeit von Trading 212, die Historie UTC
TITEL = {"entity-not-found": "Requested entity not found"}
EPS = 1e-9


def iso(ts: float, zone=UTC) -> str:
    return dt.datetime.fromtimestamp(ts, zone).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class Order:
    id: int
    ticker: str
    sym: str
    art: str                             # MARKET | LIMIT | STOP
    menge: float                         # > 0 Kauf, < 0 Verkauf
    erstellt: float
    wirksam: float                       # frühestens ab hier ausführbar
    limit: Optional[float] = None
    stop: Optional[float] = None
    gueltig: str = "DAY"
    verfall: Optional[float] = None
    status: str = "NEW"
    gefuellt: float = 0.0
    wert: float = 0.0                    # ausgeführter Wert in der Währung des Titels
    blockiert: float = 0.0               # reserviertes Bargeld in EUR (Kauf)
    herkunft: str = "API"                # API = Bot, APP = Mensch, SYSTEM
    ausgeloest: Optional[float] = None   # Stop ausgelöst um
    beendet: Optional[float] = None
    grund: str = ""
    teile: list = field(default_factory=list)      # Störung Teilausführung: [(Anteil, Wartezeit danach)]
    fills: list = field(default_factory=list)

    @property
    def kauf(self) -> bool:
        return self.menge > 0

    @property
    def rest(self) -> float:
        return abs(self.menge) - self.gefuellt

    @property
    def schnitt(self) -> float:
        return self.wert / self.gefuellt if self.gefuellt else 0.0

    def kurz(self) -> str:
        preis = f" Limit {self.limit:.2f}" if self.limit else f" Stop {self.stop:.2f}" if self.stop else ""
        nr = f" (#{self.id})" if self.id else ""
        return f"{self.art} {'KAUF' if self.kauf else 'VERKAUF'} {abs(self.menge):g} Stk{preis}{nr}"


@dataclass
class Fill:
    ts: float
    order_id: int
    ticker: str
    menge: float                         # mit Vorzeichen
    preis: float                         # in der Währung des Titels
    mitte: float                         # Mittelkurs im selben Moment (für die Spanne-Kosten)
    fx: float                            # Währung des Titels je EUR (Titel in Euro: 1)
    eur: float                           # Kontobewegung in EUR nach Gebühr, mit Vorzeichen
    gebuehr: float
    sichtbar_ab: float = 0.0


@dataclass
class Position:
    ticker: str
    sym: str
    menge: float = 0.0
    wert: float = 0.0                    # Einstandswert in der Währung des Titels
    kosten: float = 0.0                  # Einstandswert EUR ohne Gebühr
    seit: float = 0.0

    @property
    def schnitt(self) -> float:
        return self.wert / self.menge if self.menge > EPS else 0.0


@dataclass
class Episode:
    """Eine Position vom ersten Kauf bis zum letzten Verkauf: das, was wirklich auf dem Konto passiert ist."""
    ticker: str
    sym: str
    beginn: float
    ende: Optional[float] = None
    fills: list = field(default_factory=list)
    split: float = 1.0
    faktor: float = 1.0                  # Streckung des Kurses zu dieser Zeit, siehe kurse.py

    @property
    def pnl(self) -> float:
        return sum(f.eur for f in self.fills)

    @property
    def gebuehren(self) -> float:
        return sum(f.gebuehr for f in self.fills)

    @property
    def spanne_kosten(self) -> float:
        return sum(abs(f.preis - f.mitte) * abs(f.menge) / f.fx for f in self.fills)

    def mittel(self, kauf: bool) -> tuple[float, float]:
        """(Menge, Durchschnittskurs in der Währung des Titels) der Käufe bzw. Verkäufe."""
        fs = [f for f in self.fills if (f.menge > 0) == kauf]
        m = sum(abs(f.menge) for f in fs)
        return m, (sum(abs(f.menge) * f.preis for f in fs) / m if m else 0.0)

    def order_ids(self, kauf: bool) -> list[int]:
        return list(dict.fromkeys(f.order_id for f in self.fills if (f.menge > 0) == kauf))


class Abgelehnt(Exception):
    def __init__(self, status: int, code: str, text: str = ""):
        super().__init__(code)
        self.status, self.code, self.text = status, code, text or code


class Broker:
    def __init__(self, uhr, kurse: Kurse, watchlist: list[dict], *, kapital: float = 1000.0, gebuehr: float = 0.0015,
                 spanne_bp: float = 4.0, spanne_anfang: float = 3.0, anfang_min: float = 15.0, rutscher_bp: float = 5.0,
                 latenz_s: float = 0.2, ausfuehrung_s: float = 1.0, bruchteile: bool = False):
        """bruchteile: minTradeQuantity im Verzeichnis nennen. Die echte API tut das nicht, siehe _instrumente."""
        self.uhr, self.kurse = uhr, kurse
        self.start_kapital = float(kapital)
        self.bargeld = float(kapital)
        self.gebuehr = float(gebuehr)
        self.spanne, self.spanne_weit = spanne_bp / 1e4, spanne_bp / 1e4 * spanne_anfang
        self.rutscher = rutscher_bp / 1e4
        self.anfang_s = anfang_min * 60.0
        self.latenz_s, self.ausfuehrung_s = float(latenz_s), float(ausfuehrung_s)
        self.bruchteile = bool(bruchteile)
        self.symbol = {e["t212_ticker"]: e["yf_symbol"] for e in watchlist}
        self.waehrung = {e["t212_ticker"]: "USD" if e.get("market", "US") == "US" else "EUR" for e in watchlist}
        self.isin = {e["t212_ticker"]: e.get("isin", KEINE_ISIN) for e in watchlist}
        self.instrumente = self._instrumente(watchlist)
        self.pos: dict[str, Position] = {}
        self.offen: dict[int, Order] = {}
        self.orders: dict[int, Order] = {}
        self.historie: list[Order] = []
        self.fills: list[Fill] = []
        self.episoden: list[Episode] = []
        self._offene_episode: dict[str, Episode] = {}
        self._gesperrt: list[tuple[float, str, float]] = []     # Stücke kurz nach einem Storno noch reserviert
        self._versteckt: list[tuple[Fill, float]] = []          # Fills, die Portfolio/Historie noch nicht zeigen
        self._fenster: dict[str, tuple[float, int]] = {}
        self._nr = 5_000_000_000
        self.stand = uhr.jetzt
        self.ereignisse: list[dict] = []                        # nur benutzt, wenn kein Protokoll gesetzt ist
        self.protokoll: Optional[Callable] = None
        self.anfragen = 0
        self.uhr_versatz = 0.0                                  # Störung: so viele Sekunden geht die Uhr des Brokers vor der des Rechners
        self.historie_je_teil = ""                              # Störung, siehe _zeilen: "Summe" | "Teil", sonst eine Zeile je Order
        # Einhängepunkte
        self.stoerer = None                                     # stoerungen.Stoerer
        self.sicht_verzug: Callable[[Order], float] = lambda o: 0.0
        self.bei_order: list[Callable[[Order, Optional[str]], None]] = []
        self.bei_fill: list[Callable[[Order, Fill], None]] = []
        self.bei_kontostand: list[Callable[[float], None]] = []
        self.bei_split: list[Callable[[str, float], None]] = []

    # -- Protokoll --------------------------------------------------------
    def log(self, wer: str, art: str, ticker: str = "", text: str = "", ts: Optional[float] = None, **mehr) -> None:
        ts = self.uhr.jetzt if ts is None else ts
        if self.protokoll is not None:
            self.protokoll(wer, art, ticker, text, ts, **mehr)
        else:
            self.ereignisse.append({"ts": ts, "wer": wer, "art": art, "ticker": ticker, "text": text, **mehr})

    # -- Kurse ------------------------------------------------------------
    def fx(self, ticker: str, t: float) -> float:
        """Währung des Titels je Euro. Titel in Euro: 1."""
        return 1.0 if self.waehrung.get(ticker) == "EUR" else self.kurse.eurusd(t)

    def gebuehr_von(self, ticker: str) -> float:
        """Anteil, den Trading 212 für die Umrechnung nimmt. Titel in Euro: nichts."""
        return 0.0 if self.waehrung.get(ticker) == "EUR" else self.gebuehr

    def _spanne(self, sym: str, t: float) -> float:
        s = self.kurse.kalender_von(sym).sitzung(t)
        return self.spanne_weit if s and t < s[0] + self.anfang_s else self.spanne

    def geld(self, ticker: str, t: Optional[float] = None) -> float:
        """Geldkurs (dafür kann man verkaufen)."""
        t = self.uhr.jetzt if t is None else t
        sym = self.symbol[ticker]
        return self.kurse.kurs(sym, t) * (1 - self._spanne(sym, t) / 2)

    def brief(self, ticker: str, t: Optional[float] = None) -> float:
        t = self.uhr.jetzt if t is None else t
        sym = self.symbol[ticker]
        return self.kurse.kurs(sym, t) * (1 + self._spanne(sym, t) / 2)

    # -- Konto ------------------------------------------------------------
    @property
    def blockiert(self) -> float:
        return sum(o.blockiert for o in self.offen.values())

    def eigenkapital(self, t: Optional[float] = None, mitte: bool = False) -> float:
        """Bargeld und Positionen in Euro, bewertet zum Geldkurs oder (mitte) zum Mittelkurs wie in den Backtests."""
        t = self.uhr.jetzt if t is None else t
        wert = self.bargeld
        for p in self.pos.values():
            wert += p.menge * (self.kurse.kurs(p.sym, t) if mitte else self.geld(p.ticker, t)) / self.fx(p.ticker, t)
        return wert

    def reserviert(self, ticker: str) -> float:
        """Stücke, die für offene Verkaufs-Orders reserviert sind."""
        jetzt = self.uhr.jetzt
        self._gesperrt = [g for g in self._gesperrt if g[0] > jetzt]
        return (sum(o.rest for o in self.offen.values() if o.ticker == ticker and not o.kauf)
                + sum(g[2] for g in self._gesperrt if g[1] == ticker))

    # -- Markt: offene Orders bis zum Zeitpunkt t abarbeiten ---------------
    def bis(self, t: float) -> None:
        while self.offen and self.stand < t:
            best = None
            for o in self.offen.values():
                e = self._naechstes(o, t)
                if e is not None and (best is None or e[0] < best[0]):
                    best = (*e, o)
            if best is None:
                break
            ts, was, mitte, sp, o = best
            self.stand = max(self.stand, ts)
            if was == "verfall":
                self._beende(o, "CANCELLED", "abgelaufen (DAY)", ts)
                self.log("Broker", "verfallen", o.ticker, o.kurz(), ts=ts)
            elif was == "ausgeloest":
                o.ausgeloest, o.wirksam = ts, ts + 0.5
                self.log("Broker", "stop_ausgeloest", o.ticker, f"{o.kurz()} ausgelöst, Kurs {mitte:.2f}", ts=ts)
            else:
                self._fuelle(o, ts, mitte, sp)
        self.stand = max(self.stand, t)

    def _naechstes(self, o: Order, t: float):
        """Nächstes Ereignis dieser Order bis t: (Zeit, was, Mittelkurs, Spanne) oder None."""
        a = max(self.stand, o.wirksam)
        ende = t if o.verfall is None else min(t, o.verfall)
        treffer = None
        if a <= ende:
            if o.art == "MARKET" or o.ausgeloest is not None:
                ts = self.kurse.naechster_handel(o.sym, a)
                if ts is not None and ts <= ende:
                    treffer = (ts, "fill", self.kurse.kurs(o.sym, ts), self._spanne(o.sym, ts))
            else:
                r = self._erste_beruehrung(o, a, ende)
                if r is not None:
                    treffer = (r[0], "ausgeloest" if o.art == "STOP" else "fill", r[1], r[2])
        if treffer is None and o.verfall is not None and o.verfall <= t:
            return o.verfall, "verfall", 0.0, 0.0
        return treffer

    def _erste_beruehrung(self, o: Order, a: float, b: float):
        for k, auf, lo, hi in self.kurse.sitzungen(o.sym, a, b):
            v = self.kurse.verlauf(o.sym, k)
            wende = auf + self.anfang_s
            for von, bis, sp in ((lo, min(hi, wende), self.spanne_weit), (max(lo, wende), hi, self.spanne)):
                if bis <= von:
                    continue
                if o.art == "STOP":                # Verkaufs-Stop: Geldkurs <= Stop; Kauf-Stop: Briefkurs >= Stop
                    r = v.erste(von, bis, o.stop / (1 - sp / 2), True) if not o.kauf \
                        else v.erste(von, bis, o.stop / (1 + sp / 2), False)
                elif o.kauf:                       # Kauf-Limit: Briefkurs <= Limit
                    r = v.erste(von, bis, o.limit / (1 + sp / 2), True)
                else:
                    r = v.erste(von, bis, o.limit / (1 - sp / 2), False)
                if r is not None:
                    return r[0], r[1], sp
        return None

    def _fuelle(self, o: Order, ts: float, mitte: float, sp: float) -> None:
        menge = o.rest
        warten = 0.0
        if o.teile:                                 # Teilausführung (Störung)
            anteil, warten = o.teile.pop(0)
            menge = min(menge, max(self._runde(abs(o.menge) * anteil, o.ticker), self._schritt(o.ticker)))
        ab = sp / 2 + self.rutscher
        preis = mitte * (1 + ab) if o.kauf else mitte * (1 - ab)
        if o.art == "LIMIT":
            preis = min(preis, o.limit) if o.kauf else max(preis, o.limit)
        fx, satz = self.fx(o.ticker, ts), self.gebuehr_von(o.ticker)
        eur = menge * preis / fx
        geb = eur * satz
        p = self.pos.get(o.ticker)
        if o.kauf:
            if eur + geb > self.bargeld + 1e-6:
                self._beende(o, "REJECTED", "Geld reicht nicht", ts)
                self.log("Broker", "abgelehnt", o.ticker, f"{o.kurz()} bei Ausführung: Geld reicht nicht", ts=ts)
                return
            schnitt_vorher = p.schnitt if p else preis
            if p is None:
                p = self.pos[o.ticker] = Position(o.ticker, o.sym, seit=ts)
                self._offene_episode[o.ticker] = Episode(o.ticker, o.sym, ts, faktor=self.kurse.titel[o.sym].faktor)
                self.episoden.append(self._offene_episode[o.ticker])
            f = Fill(ts, o.id, o.ticker, menge, preis, mitte, fx, -(eur + geb), geb)
            self.bargeld -= eur + geb
            p.menge += menge
            p.wert += menge * preis
            p.kosten += eur
            o.blockiert *= max(0.0, 1 - menge / max(o.rest, EPS))
        else:
            if p is None or p.menge <= EPS:
                self._beende(o, "REJECTED", "keine Stücke", ts)
                self.log("Broker", "abgelehnt", o.ticker, f"{o.kurz()} bei Ausführung: keine Stücke", ts=ts)
                return
            menge = min(menge, p.menge)
            eur, geb = menge * preis / fx, menge * preis / fx * satz
            schnitt_vorher = p.schnitt
            f = Fill(ts, o.id, o.ticker, -menge, preis, mitte, fx, eur - geb, geb)
            self.bargeld += eur - geb
            anteil = menge / p.menge
            p.wert -= p.wert * anteil
            p.kosten -= p.kosten * anteil
            p.menge -= menge
        o.gefuellt += menge
        o.wert += menge * preis
        verzug = self.sicht_verzug(o)
        f.sichtbar_ab = ts + verzug
        if verzug > 0:
            self._versteckt.append((f, schnitt_vorher))
        o.fills.append(f)
        self.fills.append(f)
        ep = self._offene_episode[o.ticker]
        ep.fills.append(f)
        if o.rest <= self._schritt(o.ticker) / 2 or (not o.kauf and p.menge <= EPS):
            self._beende(o, "FILLED", "", ts)
        else:
            o.status = "PARTIALLY_FILLED"
            o.wirksam = ts + warten
        self.log("Broker", "ausgefuehrt", o.ticker,
                 f"{o.art} {'KAUF' if o.kauf else 'VERKAUF'} {menge:g} Stk @ {preis:.2f} (#{o.id})"
                 + (f", Rest {o.rest:g}" if o.status != "FILLED" else ""), ts=ts)
        if p.menge <= EPS:
            del self.pos[o.ticker]
            ep.ende = ts
            del self._offene_episode[o.ticker]
        for fn in self.bei_fill:
            fn(o, f)
        if o.kauf:
            self.kurse.nach_einstieg(o.sym, ts)

    def _beende(self, o: Order, status: str, grund: str, ts: float) -> None:
        o.status, o.grund, o.beendet, o.blockiert = status, grund, ts, 0.0
        self.offen.pop(o.id, None)
        self.historie.append(o)

    # -- Orders annehmen --------------------------------------------------
    @staticmethod
    def _schritt(ticker: str) -> float:
        """Kleinster Schritt der Stückzahl."""
        return 10.0 ** -STELLEN.get(ticker, STELLEN_SONST)

    def _runde(self, m: float, ticker: str) -> float:
        s = self._schritt(ticker)
        return math.floor(m / s + 1e-6) * s

    def nimm_order(self, art: str, ticker: str, menge: float, *, limit: Optional[float] = None,
                   stop: Optional[float] = None, gueltig: str = "DAY", herkunft: str = "API") -> Order:
        """Prüft und bucht eine neue Order. Wirft Abgelehnt mit dem Fehlercode von Trading 212."""
        t = self.uhr.jetzt
        self.bis(t)
        o = Order(self._nr + 1, ticker, self.symbol.get(ticker, ""), art, float(menge), t, t + self.ausfuehrung_s,
                  limit=limit, stop=stop, gueltig=gueltig, herkunft=herkunft)
        try:
            self._pruefe(o)
        except Abgelehnt as exc:
            o.id, o.status, o.grund = 0, "REJECTED", exc.code
            self.log("Broker", "abgelehnt", ticker, f"{o.kurz()}: {exc.code}", code=exc.code)
            for fn in self.bei_order:
                fn(o, exc.code)
            raise
        self._nr += 1
        if o.kauf:
            preis = o.limit if o.limit else self.brief(ticker)
            o.blockiert = abs(o.menge) * preis / self.fx(ticker, t) * (1 + self.gebuehr_von(ticker))
        if o.gueltig == "DAY" and o.art != "MARKET":
            handel = self.kurse.naechster_handel(o.sym, t) or t
            zone = self.kurse.kalender_von(o.sym).zone
            d = dt.datetime.fromtimestamp(handel, zone).date() + dt.timedelta(days=1)
            o.verfall = dt.datetime(d.year, d.month, d.day, tzinfo=zone).timestamp()
        if self.stoerer is not None:
            self.stoerer.neue_order(o)
        self.offen[o.id] = self.orders[o.id] = o
        self.log("Broker", "angenommen", ticker, o.kurz())
        for fn in self.bei_order:
            fn(o, None)
        return o

    def _pruefe(self, o: Order) -> None:
        if o.ticker not in self.symbol or o.sym not in self.kurse.titel:
            raise Abgelehnt(404, "entity-not-found")
        m = abs(o.menge)
        if o.herkunft == "API":
            stellen = STELLEN.get(o.ticker, STELLEN_SONST)
            if abs(m - round(m, stellen)) > EPS:
                raise Abgelehnt(400, "quantity-precision-mismatch", f"invalid quantity precision {stellen}")
            preis = o.limit or o.stop or (self.brief(o.ticker) if o.kauf else self.geld(o.ticker))
            if m * preis / self.fx(o.ticker, self.uhr.jetzt) < MINDESTWERT:
                raise Abgelehnt(400, "min-quantity-exceeded")
        if o.kauf:
            preis = o.limit if o.limit else self.brief(o.ticker)
            bedarf = m * preis / self.fx(o.ticker, self.uhr.jetzt) * (1 + self.gebuehr_von(o.ticker))
            if bedarf > self.bargeld - self.blockiert + 1e-6:
                raise Abgelehnt(400, "insufficient-free-for-stocks-buy")
        else:
            p = self.pos.get(o.ticker)
            frei = max((p.menge if p else 0.0) - self.reserviert(o.ticker), 0.0)
            if m > frei + 1e-6:                     # gemessen ohne Position. Annahme: Reservierte Stücke zählen hier nicht mit
                raise Abgelehnt(400, "selling-equity-not-owned", f"Selling more equities than owned, owned: {frei:g}")

    def storniere(self, oid: int, wer: str = "Bot") -> Order:
        self.bis(self.uhr.jetzt)
        o = self.offen.get(oid)
        if o is None:                               # auch wenn sie inzwischen ausgeführt wurde
            raise Abgelehnt(404, "entity-not-found", "Order not found")
        if o.ausgeloest is not None:                # laut API-Doku: angenommen, aber ohne Wirkung, sie wird gerade ausgeführt
            self.log("Broker", "storno_zu_spaet", o.ticker, f"{o.kurz()} wird gerade ausgeführt, Storno wirkt nicht mehr")
            return o
        if not o.kauf:
            self._gesperrt.append((self.uhr.jetzt + 0.5, o.ticker, o.rest))   # Freigabe dauert einen Moment
        self._beende(o, "CANCELLED", f"storniert ({wer})", self.uhr.jetzt)
        self.log("Broker" if wer == "Bot" else wer, "storniert", o.ticker, o.kurz())
        return o

    # -- Eingriffe von außen (Störungen) ----------------------------------
    def mensch_verkauft(self, ticker: str, anteil: float = 1.0) -> bool:
        """Jemand verkauft in der App. Dafür müssen erst die offenen Verkaufs-Orders weg."""
        self.bis(self.uhr.jetzt)
        p = self.pos.get(ticker)
        if p is None:
            return False
        for o in [x for x in self.offen.values() if x.ticker == ticker and not x.kauf and x.ausgeloest is None]:
            self.storniere(o.id, "Mensch")
        self._gesperrt = [g for g in self._gesperrt if g[1] != ticker]
        menge = p.menge if anteil >= 1 else self._runde(p.menge * anteil, ticker)
        if menge <= EPS or menge > p.menge - self.reserviert(ticker) + 1e-6:
            return False
        self.log("Mensch", "verkauf_app", ticker, f"verkauft {menge:g} von {p.menge:g} Stk von Hand in der App")
        self.nimm_order("MARKET", ticker, -menge, herkunft="APP")
        return True

    def mensch_kauft(self, ticker: str, anteil: float) -> bool:
        """Jemand kauft in der App, für einen Teil des freien Bargelds."""
        self.bis(self.uhr.jetzt)
        preis = self.brief(ticker) / self.fx(ticker, self.uhr.jetzt) * (1 + self.gebuehr_von(ticker))
        menge = self._runde(anteil * (self.bargeld - self.blockiert) / preis, ticker)
        if menge * preis < MINDESTWERT:
            return False
        self.log("Mensch", "kauf_app", ticker, f"kauft {menge:g} Stk von Hand in der App")
        self.nimm_order("MARKET", ticker, menge, herkunft="APP")
        return True

    def geld_bewegen(self, betrag: float) -> float:
        """Jemand zahlt Geld ein oder hebt welches ab (höchstens das freie Bargeld). Zurück: der bewegte Betrag."""
        self.bis(self.uhr.jetzt)
        betrag = round(max(betrag, -(self.bargeld - self.blockiert)), 2)
        self.bargeld += betrag
        self.log("Mensch", "geld", "", f"{'zahlt' if betrag > 0 else 'hebt'} {abs(betrag):.2f} € {'ein' if betrag > 0 else 'ab'}")
        return betrag

    def verwirf_rest(self, oid: int, grund: str) -> bool:
        """Der Broker selbst verwirft, was von einer Order noch offen ist. Schon Ausgeführtes bleibt."""
        self.bis(self.uhr.jetzt)
        o = self.offen.get(oid)
        if o is None:
            return False
        self._beende(o, "CANCELLED", grund, self.uhr.jetzt)
        self.log("Broker", "verworfen", o.ticker, f"{o.kurz()}: {grund}, ausgeführt sind {o.gefuellt:g} Stk")
        return True

    def aktiensplit(self, ticker: str, verhaeltnis: float) -> None:
        """Aktiensplit bei geschlossener Börse: mehr Stücke, kleinerer Kurs, offene Orders des Titels verfallen."""
        self.bis(self.uhr.jetzt)
        self.log("Markt", "split", ticker, f"Aktiensplit 1:{verhaeltnis:g}")
        for o in [x for x in self.offen.values() if x.ticker == ticker]:
            self._beende(o, "CANCELLED", "Aktiensplit", self.uhr.jetzt)
            self.log("Broker", "storniert", ticker, f"{o.kurz()} wegen Aktiensplit")
        p = self.pos.get(ticker)
        if p is not None:
            p.menge = self._runde(p.menge * verhaeltnis, ticker)        # krumme Reste zahlt der Broker aus (hier vernachlässigt)
            self._offene_episode[ticker].split *= verhaeltnis
        self.kurse.split(self.symbol[ticker], verhaeltnis)
        for fn in self.bei_split:
            fn(ticker, verhaeltnis)

    # ------------------------------------------------------------------
    # HTTP-Schnittstelle
    # ------------------------------------------------------------------
    def _instrumente(self, watchlist: list[dict]) -> list[dict]:
        def eintrag(ticker, name, waehrung, isin=KEINE_ISIN, art="STOCK"):
            e = {"ticker": ticker, "type": art, "workingScheduleId": 71, "isin": isin,
                 "currencyCode": waehrung, "name": name, "shortName": ticker.split("_")[0],
                 "maxOpenQuantity": 100000.0, "addedOn": "2018-07-12T07:10:11.000+03:00", "extendedHours": True}
            if self.bruchteile:                     # fehlt in der echten API: Der Bot kauft dann nur ganze Aktien
                e["minTradeQuantity"] = self._schritt(ticker)
            return e
        liste = [eintrag(e["t212_ticker"], e.get("name", ""), self.waehrung[e["t212_ticker"]], self.isin[e["t212_ticker"]],
                         e.get("type", "STOCK")) for e in watchlist]
        # Der Bot vertraut dem Verzeichnis erst ab 100 Einträgen, deshalb mit Platzhaltern auffüllen
        return liste + [eintrag(f"FUELL{i:03d}_US_EQ", f"Platzhalter {i}", "USD") for i in range(max(0, 130 - len(liste)))]

    def http(self, request: httpx.Request) -> httpx.Response:
        """Einstiegspunkt für httpx.MockTransport."""
        self.anfragen += 1
        self.uhr.sleep(self.latenz_s / 2)
        pfad = request.url.path
        pfad = pfad[pfad.index("/equity"):] if "/equity" in pfad else pfad
        methode = request.method
        koerper = json.loads(request.content) if request.content else {}
        if self.stoerer is not None:
            antwort = self.stoerer.vor_anfrage(methode, pfad, koerper, request)
            if antwort is not None:
                return antwort
        status, daten, kopf = self.bearbeite(methode, pfad, dict(request.url.params), koerper)
        kopf = {**kopf, "date": formatdate(self.uhr.jetzt + self.uhr_versatz, usegmt=True)}
        if self.stoerer is not None:
            antwort = self.stoerer.nach_anfrage(methode, pfad, koerper, request, status, daten)
            if antwort is not None:
                return antwort
        self.uhr.sleep(self.latenz_s / 2)
        if daten is None:
            return httpx.Response(status, headers=kopf)
        return httpx.Response(status, headers=kopf, json=daten)

    def _rate(self, schluessel: str) -> tuple[bool, dict]:
        n, dauer = RATEN[schluessel]
        jetzt = self.uhr.jetzt
        start, genutzt = self._fenster.get(schluessel, (-1e18, 0))
        if jetzt >= start + dauer:
            start, genutzt = jetzt, 0
        frei = genutzt < n
        genutzt += 1 if frei else 0
        self._fenster[schluessel] = (start, genutzt)
        return frei, {"x-ratelimit-limit": str(n), "x-ratelimit-period": str(dauer), "x-ratelimit-used": str(genutzt),
                      "x-ratelimit-remaining": str(n - genutzt), "x-ratelimit-reset": str(math.ceil(start + dauer))}

    def bearbeite(self, methode: str, pfad: str, params: dict, koerper: dict) -> tuple[int, object, dict]:
        """Beantwortet eine Anfrage: (HTTP-Status, JSON-Inhalt, Kopfzeilen)."""
        self.bis(self.uhr.jetzt)
        schluessel = f"{methode} {pfad}"
        oid = None
        if pfad.startswith("/equity/orders/") and pfad.rsplit("/", 1)[1].isdigit():
            oid = int(pfad.rsplit("/", 1)[1])
            schluessel = "GET /equity/orders/id" if methode == "GET" else f"{methode} /equity/orders"
        if schluessel not in RATEN:
            return 404, {"code": "not-found", "path": pfad}, {}
        frei, kopf = self._rate(schluessel)
        if not frei:
            self.log("Broker", "rate_limit", "", f"429 bei {schluessel}")
            return 429, {"code": "TooManyRequests"}, kopf
        try:
            if oid is not None:
                if methode == "DELETE":
                    self.storniere(oid)
                    return 200, None, kopf
                if oid not in self.offen:
                    raise Abgelehnt(404, "entity-not-found", "Order not found")
                return 200, self.order_json(self.offen[oid]), kopf
            return 200, getattr(self, "_" + self._WEGE[schluessel])(params, koerper), kopf
        except Abgelehnt as exc:
            return exc.status, {"type": f"/api-errors/{exc.code}", "title": TITEL.get(exc.code, exc.code), "status": exc.status,
                                "detail": exc.text}, kopf

    _WEGE = {
        "GET /equity/account/cash": "konto", "GET /equity/account/info": "info", "GET /equity/portfolio": "portfolio",
        "GET /equity/metadata/instruments": "verzeichnis", "GET /equity/orders": "offene",
        "GET /equity/history/orders": "verlauf", "POST /equity/orders/market": "neu_market",
        "POST /equity/orders/limit": "neu_limit", "POST /equity/orders/stop": "neu_stop",
    }

    def _konto(self, params, koerper) -> dict:
        t = self.uhr.jetzt
        blockiert = self.blockiert
        investiert = sum(p.kosten for p in self.pos.values())
        gesamt = self.eigenkapital(t)
        for fn in self.bei_kontostand:
            fn(round(gesamt, 2))
        return {"free": round(self.bargeld - blockiert, 2), "total": round(gesamt, 2),
                "ppl": round(gesamt - self.bargeld - investiert, 2), "result": 0.0, "invested": round(investiert, 2),
                "pieCash": 0.0, "blocked": round(blockiert, 2)}

    def _info(self, params, koerper) -> dict:
        return {"currencyCode": "EUR", "id": 1}

    def _portfolio(self, params, koerper) -> list:
        t = self.uhr.jetzt
        mengen = {p.ticker: [p.menge, p.schnitt, p.kosten, p.seit] for p in self.pos.values()}
        if self._versteckt:                         # Störung: frische Fills sind noch nicht sichtbar
            self._versteckt = [v for v in self._versteckt if v[0].sichtbar_ab > t]
            for f, schnitt in self._versteckt:
                m = mengen.setdefault(f.ticker, [0.0, schnitt, 0.0, f.ts])
                m[0] -= f.menge
        out = []
        for tk, (menge, schnitt, kosten, seit) in mengen.items():
            if menge <= EPS:
                continue
            kurs = self.geld(tk, t)
            wert = menge * kurs / self.fx(tk, t)
            out.append({"ticker": tk, "quantity": round(menge, 6), "averagePrice": round(schnitt, 6),
                        "currentPrice": round(kurs, 6), "ppl": round(wert - kosten, 2), "fxPpl": 0.0,
                        "initialFillDate": iso(seit + self.uhr_versatz), "frontend": "API", "maxBuy": 0.0,
                        "maxSell": round(max(menge - self.reserviert(tk), 0.0), 6), "pieQuantity": 0.0})
        return out

    def _verzeichnis(self, params, koerper) -> list:
        return self.instrumente

    def order_json(self, o: Order, historie: bool = False) -> dict:
        waehrung, erstellt = self.waehrung.get(o.ticker, "USD"), o.erstellt + self.uhr_versatz
        d = {"id": o.id, "ticker": o.ticker, "type": o.art, "side": "BUY" if o.kauf else "SELL", "quantity": round(o.menge, 6),
             "filledQuantity": round(o.gefuellt if o.kauf else -o.gefuellt, 6) or 0.0,      # Verkäufe mit Minus (gemessen 2026-12-28)
             "status": o.status, "strategy": "QUANTITY", "currency": waehrung,
             "createdAt": iso(math.floor(erstellt)) if historie else iso(erstellt, SOFIA),
             "extendedHours": False, "initiatedFrom": "API" if o.herkunft == "API" else "IOS",
             "instrument": {"ticker": o.ticker, "name": o.sym, "currency": waehrung, "isin": self.isin.get(o.ticker, KEINE_ISIN)}}
        if not historie:                            # beides steht in der Historie nicht
            d["timeInForce"] = o.gueltig
            if o.gefuellt:
                d["filledValue"] = round(o.wert, 6)
        if o.limit:
            d["limitPrice"] = o.limit
        if o.stop:
            d["stopPrice"] = o.stop
        return d

    def _offene(self, params, koerper) -> list:
        return [self.order_json(o) for o in self.offen.values()]

    def _verlauf(self, params, koerper) -> dict:
        n = min(int(params.get("limit", 20)), 50)
        t = self.uhr.jetzt
        items = []
        for o in reversed(self.historie):
            if len(items) >= n:
                break
            if params.get("ticker") not in (None, o.ticker):
                continue
            if o.fills and o.fills[-1].sichtbar_ab > t:
                continue                            # Störung: Historie hängt hinterher
            items += self._zeilen(o)
        return {"items": items[:n], "nextPagePath": None}

    def _zeilen(self, o: Order) -> list[dict]:
        """Die Zeilen einer erledigten Order in der Historie. Gemessen am 2026-12-28 mit 50 Orders: eine Zeile je Order. Eine Order in
        mehreren Teilen war nicht dabei. Falls die mehrere Zeilen bekommt, gibt es `historie_je_teil`: Jede Teilausführung steht in einer
        eigenen Zeile, neueste zuerst. Als filledQuantity nennt jede die ganze Menge („Summe“) oder nur die dieses Teils („Teil“)."""
        if not self.historie_je_teil or len(o.fills) < 2:
            return [self._zeile(o, o, o.id + 1)]
        teile = [replace(o, fills=[f], gefuellt=abs(f.menge), wert=abs(f.menge) * f.preis) for f in reversed(o.fills)]
        return [self._zeile(o if self.historie_je_teil == "Summe" else teil, teil, o.id * 10 + i) for i, teil in enumerate(teile)]

    def _zeile(self, order: Order, o: Order, nr: int) -> dict:
        it = {"order": self.order_json(order, historie=True)}
        if o.fills:
            netto = sum(f.eur for f in o.fills)
            it["fill"] = {"id": nr, "price": round(o.schnitt, 6), "quantity": round(math.copysign(o.gefuellt, o.menge), 6),
                          "filledAt": iso(o.fills[-1].ts + self.uhr_versatz), "type": "TRADE", "tradingMethod": "TOTV",
                          "walletImpact": {"currency": "EUR", "netValue": round(netto, 2), "fxRate": round(1 / o.fills[-1].fx, 6),
                                           **({} if o.kauf else {"realisedProfitLoss": 0.0}),      # der Wert ist nicht nachgebaut, der Bot liest ihn nicht
                                           "taxes": [] if self.waehrung.get(o.ticker) == "EUR" else [
                                               {"name": "CURRENCY_CONVERSION_FEE", "currency": "EUR",
                                                "quantity": round(-sum(f.gebuehr for f in o.fills), 2),
                                                "chargedAt": iso(o.fills[-1].ts + self.uhr_versatz)}]}}
        return it

    def _neu_market(self, params, k) -> dict:
        return self.order_json(self.nimm_order("MARKET", k["ticker"], float(k["quantity"])))

    def _neu_limit(self, params, k) -> dict:
        return self.order_json(self.nimm_order("LIMIT", k["ticker"], float(k["quantity"]), limit=float(k["limitPrice"]),
                                               gueltig=k.get("timeValidity", "DAY")))

    def _neu_stop(self, params, k) -> dict:
        return self.order_json(self.nimm_order("STOP", k["ticker"], float(k["quantity"]), stop=float(k["stopPrice"]),
                                               gueltig=k.get("timeValidity", "DAY")))
