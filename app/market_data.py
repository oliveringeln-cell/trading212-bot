"""
Marktdaten-Beschaffung über yfinance.

Trading212 liefert über die Public API keine historischen Kerzendaten,
daher werden Kursdaten für die technische Analyse über yfinance geladen.
Hinweise:
  - 1m-Kerzen: yfinance liefert i.d.R. nur die letzten ~7 Tage.
  - 5m/15m-Kerzen: i.d.R. bis zu ~60 Tage.
  - Für Daytrading/Scalping reicht ein kurzer Lookback (siehe settings["lookback_period"]).

WICHTIG – Timeout-Schutz:
yfinance nutzt intern curl_cffi, das bei einem hängenden Netzwerk-Aufruf den
kompletten Python-Prozess blockieren kann (auch ein Hintergrund-Thread hilft
dann nichts mehr, da der GIL/Netzwerk-Call den Interpreter blockiert). Deshalb
läuft der eigentliche Abruf hier in einem KOMPLETT SEPARATEN Prozess, der bei
Überschreitung von `timeout_seconds` zwangsweise beendet wird (echtes Kill auf
Betriebssystem-Ebene) – die Bot-Engine läuft dadurch garantiert weiter, auch
wenn yfinance/Yahoo mal nicht antwortet.
"""
from __future__ import annotations

import logging
import multiprocessing as mp

import pandas as pd
import yfinance as yf

logger = logging.getLogger("market_data")

_INTERVAL_MAP = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1d": "1d",   # Tageskerzen (Swing-Modus)
}

# yfinance begrenzt den möglichen Zeitraum je nach Intervall
_MAX_PERIOD = {
    "1m": "5d",
    "5m": "60d",
    "15m": "60d",
    "1d": "2y",
}

DEFAULT_FETCH_TIMEOUT_SECONDS = 20


class MarketDataError(RuntimeError):
    pass


def _fetch_candles_impl(symbol: str, timeframe: str, lookback_period: str | None) -> pd.DataFrame:
    """Der eigentliche (potenziell blockierende) yfinance-Abruf. Läuft in einem
    eigenen Prozess, siehe `fetch_candles()` unten – nicht direkt aufrufen."""
    interval = _INTERVAL_MAP.get(timeframe)
    if interval is None:
        raise MarketDataError(f"Nicht unterstützter Timeframe: {timeframe}")

    period = lookback_period or _MAX_PERIOD[timeframe]

    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval, auto_adjust=False)
    except Exception as exc:  # yfinance wirft diverse Exceptions je nach Fehlerursache
        raise MarketDataError(f"Konnte Kursdaten für {symbol} nicht laden: {exc}") from exc

    if df is None or df.empty:
        raise MarketDataError(f"Keine Kursdaten für {symbol} erhalten (Symbol/Timeframe prüfen).")

    df = df.rename(columns={
        "Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume",
    })
    return df[["open", "high", "low", "close", "volume"]].dropna()


def _download_worker(symbol: str, timeframe: str, lookback_period: str | None, q: "mp.Queue") -> None:
    try:
        q.put(("ok", _fetch_candles_impl(symbol, timeframe, lookback_period)))
    except Exception as exc:
        q.put(("error", exc))


def fetch_candles(symbol: str, timeframe: str, lookback_period: str | None = None,
                   timeout_seconds: int = DEFAULT_FETCH_TIMEOUT_SECONDS) -> pd.DataFrame:
    """
    Lädt OHLCV-Kerzen für ein Symbol – mit hartem Zeitlimit (siehe Modul-Docstring).

    :param symbol: yfinance-Symbol, z.B. "AAPL"
    :param timeframe: "1m" | "5m" | "15m" | "1d"
    :param lookback_period: yfinance-Periodenstring (z.B. "5d"); wird ggf. auf das
                             für das Intervall maximal sinnvolle Maß begrenzt.
    :param timeout_seconds: nach dieser Zeit wird der Abruf zwangsweise abgebrochen.
    :return: DataFrame mit Spalten Open/High/Low/Close/Volume, Index = Zeitstempel (UTC)
    """
    q: "mp.Queue" = mp.Queue()
    p = mp.Process(target=_download_worker, args=(symbol, timeframe, lookback_period, q), daemon=True)
    p.start()
    p.join(timeout=timeout_seconds)

    if p.is_alive():
        p.terminate()
        p.join(timeout=3)
        raise MarketDataError(
            f"Kursabruf für {symbol} hat länger als {timeout_seconds}s gedauert und wurde abgebrochen."
        )

    try:
        status, payload = q.get_nowait()
    except Exception as exc:
        raise MarketDataError(f"Kursabruf für {symbol} lieferte kein Ergebnis (Prozess-Fehler: {exc})")

    if status == "error":
        if isinstance(payload, MarketDataError):
            raise MarketDataError(str(payload))
        raise MarketDataError(f"Konnte Kursdaten für {symbol} nicht laden: {payload}")
    return payload


def _earnings_worker(symbol: str, q: "mp.Queue") -> None:
    try:
        cal = yf.Ticker(symbol).calendar
        raw = []
        if isinstance(cal, dict):
            raw = cal.get("Earnings Date") or []
        elif isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index:
            raw = list(cal.loc["Earnings Date"].dropna())
        if not isinstance(raw, (list, tuple)):
            raw = [raw]
        q.put(("ok", sorted(pd.Timestamp(d).date() for d in raw)))
    except Exception as exc:
        q.put(("error", str(exc)))


def fetch_next_earnings(symbol: str, timeout_seconds: int = DEFAULT_FETCH_TIMEOUT_SECONDS):
    """Naechster Quartalszahlen-Termin (datetime.date) laut Yahoo, oder None (kein Termin bekannt, z. B. ETF).
    Wirft MarketDataError, wenn der Abruf scheitert. Liegt der Termin in der Vergangenheit, wird er ignoriert."""
    q: "mp.Queue" = mp.Queue()
    p = mp.Process(target=_earnings_worker, args=(symbol, q), daemon=True)
    p.start()
    p.join(timeout=timeout_seconds)
    if p.is_alive():
        p.terminate()
        p.join(timeout=3)
        raise MarketDataError(f"Earnings-Abruf fuer {symbol} hat laenger als {timeout_seconds}s gedauert.")
    try:
        status, payload = q.get_nowait()
    except Exception as exc:
        raise MarketDataError(f"Earnings-Abruf fuer {symbol} lieferte kein Ergebnis: {exc}")
    if status == "error":
        raise MarketDataError(f"Earnings-Termin fuer {symbol} nicht ladbar: {payload}")
    today = pd.Timestamp.now().date()
    upcoming = [d for d in payload if d >= today]
    return upcoming[0] if upcoming else None


def fetch_twelvedata_quote(symbol: str, api_key: str, timeout_seconds: int = 10) -> tuple[float, float]:
    """(letzter Kurs, Alter in Minuten) von Twelve Data (/quote). Fuer US-Aktien im kostenlosen Basic-Plan in Echtzeit.
    Wirft MarketDataError bei jedem Problem (Netz, Limit, unbekanntes Symbol, fehlender Zeitstempel)."""
    import json
    import time
    import urllib.parse
    import urllib.request
    url = "https://api.twelvedata.com/quote?" + urllib.parse.urlencode({"symbol": symbol, "apikey": api_key})
    try:
        with urllib.request.urlopen(url, timeout=timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise MarketDataError(f"Twelve-Data-Abruf fuer {symbol} fehlgeschlagen: {exc}") from exc
    if not isinstance(data, dict) or data.get("status") == "error" or "close" not in data:
        msg = data.get("message") if isinstance(data, dict) else data
        raise MarketDataError(f"Twelve Data lieferte keinen Kurs fuer {symbol}: {msg}")
    try:
        price = float(data["close"])
        ts = float(data["timestamp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise MarketDataError(f"Twelve-Data-Antwort fuer {symbol} unvollstaendig: {exc}") from exc
    if price <= 0:
        raise MarketDataError(f"Twelve Data: ungueltiger Kurs {price} fuer {symbol}")
    return price, max(0.0, (time.time() - ts) / 60.0)


def is_market_likely_open(symbol: str) -> bool:
    """Grobe Prüfung, ob der letzte Datenpunkt "frisch" ist (Handelszeit-Heuristik)."""
    try:
        df = fetch_candles(symbol, "5m", "1d")
    except MarketDataError:
        return False
    if df.empty:
        return False
    last_ts = df.index[-1]
    now = pd.Timestamp.now(tz=last_ts.tz) if last_ts.tzinfo else pd.Timestamp.now()
    return (now - last_ts) < pd.Timedelta(minutes=20)
