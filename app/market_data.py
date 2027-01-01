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

# Zweite Quelle, nur fuer Schlusskurse: die US-Notenbank (Datenbank FRED, kostenlos, ohne Anmeldung). Ihre Zahlen kommen direkt von der Nasdaq.
# Beim Nasdaq-100 sind es seit 2010 dieselben wie bei Yahoo: An 2 von rund 4.270 Tagen lagen sie auseinander, um 0,09 und 0,03 %.
# Der Schluss von gestern steht dort gegen 5:40 Uhr deutscher Zeit.
FRED = "fred:"              # so beginnt ein Symbol, das von dort kommen soll, zum Beispiel "fred:NASDAQ100"


class MarketDataError(RuntimeError):
    pass


def _fetch_candles_impl(symbol: str, timeframe: str, lookback_period: str | None) -> pd.DataFrame:
    """Der eigentliche (potenziell blockierende) yfinance-Abruf. Läuft in einem
    eigenen Prozess, siehe `fetch_candles()` unten – nicht direkt aufrufen."""
    interval = _INTERVAL_MAP.get(timeframe)
    if interval is None:
        raise MarketDataError(f"Nicht unterstützter Timeframe: {timeframe}")
    if symbol.startswith(FRED):
        if timeframe != "1d":
            raise MarketDataError(f"{symbol}: Die US-Notenbank hat nur Schlusskurse")
        return _fred_schlusskurse(symbol[len(FRED):])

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


def _fred_schlusskurse(reihe: str) -> pd.DataFrame:
    """Schlusskurse der letzten zwei Jahre von der US-Notenbank. Mehr hat sie nicht: open, high und low wiederholen den Schluss."""
    import io
    import ssl
    import urllib.parse
    import urllib.request

    import certifi      # Zertifikate aus dem Paket, wie bei den Handy-Nachrichten: Python auf dem Mac findet oft keine eigenen
    seit = pd.Timestamp.now() - pd.Timedelta(days=740)
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv?" + urllib.parse.urlencode({"id": reihe, "cosd": f"{seit:%Y-%m-%d}"})
    try:
        with urllib.request.urlopen(url, timeout=15, context=ssl.create_default_context(cafile=certifi.where())) as antwort:
            tabelle = pd.read_csv(io.BytesIO(antwort.read()))
        tage = pd.DatetimeIndex(pd.to_datetime(tabelle.iloc[:, 0], format="%Y-%m-%d"))
        schluss = pd.to_numeric(tabelle.iloc[:, 1], errors="coerce").to_numpy()        # an Feiertagen steht dort nichts oder ein Punkt
    except Exception as exc:
        raise MarketDataError(f"US-Notenbank: Reihe {reihe} nicht abrufbar ({exc})") from exc
    df = pd.DataFrame({spalte: schluss for spalte in ("open", "high", "low", "close")} | {"volume": 0.0}, index=tage).dropna()
    if df.empty:
        raise MarketDataError(f"US-Notenbank: Reihe {reihe} ist leer")
    return df


def _run_isolated(worker, args: tuple, timeout_seconds: float, was: str):
    """Fuehrt `worker(*args, kanal)` in einem eigenen Prozess aus und gibt dessen Antwort zurueck.

    Die Reihenfolge ist wichtig: erst die Antwort abholen, dann auf das Ende des Prozesses warten. Andersherum bleibt
    der Prozess bei einer groesseren Antwort beim Abgeben stehen, weil der Zwischenspeicher voll ist (Windows: 8 KB,
    ein Jahr Tageskerzen sind 13 KB), und der fertige Abruf sieht wie ein Timeout aus."""
    empfang, kanal = mp.Pipe(duplex=False)
    p = mp.Process(target=worker, args=(*args, kanal), daemon=True)
    fertig = False
    try:
        p.start()
        kanal.close()                               # sonst faellt nicht auf, wenn der Prozess ohne Antwort stirbt
        if not empfang.poll(timeout_seconds):
            raise MarketDataError(f"{was} hat länger als {timeout_seconds}s gedauert und wurde abgebrochen.")
        status, payload = empfang.recv()
        fertig = True
    except (EOFError, OSError) as exc:
        raise MarketDataError(f"{was} lieferte kein Ergebnis (Prozess-Fehler: {exc!r})") from exc
    finally:
        empfang.close()
        if fertig:
            p.join(timeout=3)
        if p.is_alive():
            p.kill()                                # nicht terminate(): das kann ein Prozess unter Linux ignorieren
            p.join(timeout=3)
    if status == "error":
        raise MarketDataError(payload)
    return payload


def _download_worker(symbol: str, timeframe: str, lookback_period: str | None, kanal) -> None:
    try:
        antwort = ("ok", _fetch_candles_impl(symbol, timeframe, lookback_period))
    except MarketDataError as exc:
        antwort = ("error", str(exc))
    except Exception as exc:
        antwort = ("error", f"Konnte Kursdaten für {symbol} nicht laden: {exc}")
    kanal.send(antwort)


def fetch_candles(symbol: str, timeframe: str, lookback_period: str | None = None,
                   timeout_seconds: int = DEFAULT_FETCH_TIMEOUT_SECONDS) -> pd.DataFrame:
    """
    Lädt OHLCV-Kerzen für ein Symbol – mit hartem Zeitlimit (siehe Modul-Docstring).

    :param symbol: yfinance-Symbol, z.B. "AAPL", oder "fred:REIHE" fuer Schlusskurse der US-Notenbank
    :param timeframe: "1m" | "5m" | "15m" | "1d"
    :param lookback_period: yfinance-Periodenstring (z.B. "5d"); wird ggf. auf das
                             für das Intervall maximal sinnvolle Maß begrenzt.
    :param timeout_seconds: nach dieser Zeit wird der Abruf zwangsweise abgebrochen.
    :return: DataFrame mit Spalten Open/High/Low/Close/Volume, Index = Zeitstempel (UTC)
    """
    return _run_isolated(_download_worker, (symbol, timeframe, lookback_period), timeout_seconds,
                         f"Kursabruf für {symbol}")


def _earnings_worker(symbol: str, kanal) -> None:
    try:
        cal = yf.Ticker(symbol).calendar
        raw = []
        if isinstance(cal, dict):
            raw = cal.get("Earnings Date") or []
        elif isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index:
            raw = list(cal.loc["Earnings Date"].dropna())
        if not isinstance(raw, (list, tuple)):
            raw = [raw]
        antwort = ("ok", sorted(pd.Timestamp(d).date() for d in raw))
    except Exception as exc:
        antwort = ("error", f"Earnings-Termin fuer {symbol} nicht ladbar: {exc}")
    kanal.send(antwort)


def fetch_next_earnings(symbol: str, timeout_seconds: int = DEFAULT_FETCH_TIMEOUT_SECONDS):
    """Naechster Quartalszahlen-Termin (datetime.date) laut Yahoo, oder None (kein Termin bekannt, z. B. ETF).
    Wirft MarketDataError, wenn der Abruf scheitert. Liegt der Termin in der Vergangenheit, wird er ignoriert."""
    payload = _run_isolated(_earnings_worker, (symbol,), timeout_seconds, f"Earnings-Abruf fuer {symbol}")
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
