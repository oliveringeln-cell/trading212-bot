"""Datenquellen. v1: Yahoo Finance Chart-Endpunkt (inoffiziell, direkt per HTTP, ohne yfinance-Bibliothek)."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


class SourceError(RuntimeError):
    def __init__(self, msg: str, permanent: bool = False):
        super().__init__(msg)
        self.permanent = permanent  # z.B. unbekanntes Symbol: nicht erneut versuchen


class YahooChart:
    name = "yahoo"
    HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")

    def __init__(self, min_interval_seconds: float = 1.0, timeout: int = 20, retries: int = 3):
        self.min_interval = float(min_interval_seconds)
        self.timeout = timeout
        self.retries = retries
        self._lock = threading.Lock()
        self._last = 0.0
        self.blocked_until = 0.0   # Circuit-Breaker: nach 429 laenger pausieren statt hämmern
        self.breaker_minutes = 15

    def _throttle(self) -> None:
        with self._lock:
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()

    def fetch(self, symbol: str, interval: str, rng: str) -> list[tuple]:
        """Liefert [(ts, open, high, low, close, adj_close, volume)] aufsteigend nach Zeit."""
        last_err = "unbekannt"
        if time.time() < self.blocked_until:
            raise SourceError(f"{symbol}: Quelle pausiert (Circuit-Breaker, noch {int(self.blocked_until - time.time())}s)")
        for attempt in range(self.retries):
            host = self.HOSTS[attempt % len(self.HOSTS)]
            url = (f"https://{host}/v8/finance/chart/{urllib.parse.quote(symbol, safe='')}"
                   f"?range={rng}&interval={interval}&includePrePost=false&events=div%2Csplit")
            self._throttle()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                return self._parse(symbol, payload)
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code}"
                if exc.code == 404:
                    raise SourceError(f"{symbol}: Symbol unbekannt (404)", permanent=True) from exc
                time.sleep(3 if exc.code == 429 else (min(2 ** attempt * 2, 15) if exc.code >= 500 else 1))
            except SourceError:
                raise
            except Exception as exc:  # Netzwerk, JSON ...
                last_err = f"{type(exc).__name__}: {exc}"
                time.sleep(2)
        if last_err == "HTTP 429":
            self.blocked_until = time.time() + self.breaker_minutes * 60
        raise SourceError(f"{symbol}: Abruf fehlgeschlagen nach {self.retries} Versuchen ({last_err})")

    @staticmethod
    def _parse(symbol: str, payload: dict) -> list[tuple]:
        chart = (payload or {}).get("chart") or {}
        if chart.get("error"):
            desc = (chart["error"] or {}).get("description", "Fehler")
            raise SourceError(f"{symbol}: {desc}", permanent="No data found" in desc or "not found" in desc.lower())
        res = (chart.get("result") or [None])[0]
        if not res or not res.get("timestamp"):
            raise SourceError(f"{symbol}: keine Daten")
        ts = res["timestamp"]
        q = res["indicators"]["quote"][0]
        adj = ((res["indicators"].get("adjclose") or [{}])[0] or {}).get("adjclose")
        out = []
        for i, t in enumerate(ts):
            c = q["close"][i]
            if c is None or q["open"][i] is None or q["high"][i] is None or q["low"][i] is None:
                continue
            a = adj[i] if adj and adj[i] is not None else c
            v = q["volume"][i] if q["volume"][i] is not None else 0
            out.append((int(t), float(q["open"][i]), float(q["high"][i]), float(q["low"][i]), float(c), float(a), float(v)))
        if not out:
            raise SourceError(f"{symbol}: nur leere Kerzen")
        return out
