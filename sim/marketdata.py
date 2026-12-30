"""Kursdaten fuer die Papier-Simulation: nur yfinance, gebuendelt und gedrosselt.

- Ein Abruf holt alle Ticker auf einmal (`yf.download` mit Liste).
- Zwischen zwei Abrufen liegen mindestens MIN_INTERVAL Sekunden (Yahoo drosselt Server).
- Fehler werden als Exception weitergereicht, der Aufrufer macht den Rueckoff.
- US-Handelskalender (NYSE) mit Feiertagen und verkuerzten Tagen 2026/2027, Xetra-Kalender fuer jedes Jahr.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent
INDEX_SYMBOL = "^GSPC"
MIN_INTERVAL = 60.0          # Sekunden zwischen zwei Yahoo-Abrufen

# NYSE-Feiertage (geschlossen) und verkuerzte Tage (Schluss 13:00 ET)
HOLIDAYS = {
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3), date(2026, 5, 25),
    date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7), date(2026, 11, 26), date(2026, 12, 25),
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26), date(2027, 5, 31),
    date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6), date(2027, 11, 25), date(2027, 12, 24),
}
EARLY_CLOSE = {date(2026, 11, 27), date(2026, 12, 24), date(2027, 11, 26)}


def us_universe(path: Path | None = None) -> list[str]:
    """US-Titel aus watchlist.json (Feld market = US)."""
    p = path or ROOT / "watchlist.json"
    wl = json.loads(Path(p).read_text(encoding="utf-8"))
    return [e["yf_symbol"] for e in wl if str(e.get("market", "")).upper() == "US"]


# ---------------------------------------------------------------------------
# Kalender
def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def session_times(d: date) -> tuple[datetime, datetime]:
    """Eroeffnung und Schluss (ET, tz-aware) eines Handelstags."""
    close = dtime(13, 0) if d in EARLY_CLOSE else dtime(16, 0)
    return datetime.combine(d, dtime(9, 30), ET), datetime.combine(d, close, ET)


def now_et(now_utc: datetime | None = None) -> datetime:
    return (now_utc or datetime.now(timezone.utc)).astimezone(ET)


def market_state(now_utc: datetime | None = None) -> str:
    """'open', 'pre' (Handelstag, vor Eroeffnung), 'post' (Handelstag, nach Schluss) oder 'closed'."""
    n = now_et(now_utc)
    if not is_trading_day(n.date()):
        return "closed"
    o, c = session_times(n.date())
    if n < o:
        return "pre"
    if n < c:
        return "open"
    return "post"


def last_final_day(now_utc: datetime | None = None, grace_min: int = 20, offen=is_trading_day) -> date:
    """Letzter Handelstag, dessen Tageskerze abgeschlossen ist (Schluss + grace_min vorbei).
    offen: Funktion, die sagt, welche Tage zaehlen. Normal sind das die Handelstage der US-Boerse."""
    n = now_et(now_utc)
    d = n.date()
    if offen(d):
        _, c = session_times(d)
        if n >= c + timedelta(minutes=grace_min):
            return d
    d -= timedelta(days=1)
    while not offen(d):
        d -= timedelta(days=1)
    return d


# Xetra-Kalender: noetig, um 'Boerse zu' von 'Yahoo liefert noch nicht' zu unterscheiden
def _ostern(jahr: int) -> date:
    """Ostersonntag (Formel nach Gauss/Lichtenberg)."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    monat, tag = divmod(h + m - 7 * n + 114, 31)
    return date(jahr, monat, tag + 1)


def xetra_offen(d: date) -> bool:
    """Handelstag an Xetra? Zu: Wochenende, Neujahr, Karfreitag, Ostermontag, 1. Mai, 24.-26. und 31. Dezember."""
    if d.weekday() >= 5 or (d.month, d.day) in ((1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31)):
        return False
    o = _ostern(d.year)
    return d not in (o - timedelta(days=2), o + timedelta(days=1))


def naechster_xetra_tag(d: date) -> date:
    """Der erste Handelstag an Xetra nach dem Tag d."""
    d += timedelta(days=1)
    while not xetra_offen(d):
        d += timedelta(days=1)
    return d


# ---------------------------------------------------------------------------
# Abruf
_last_call = [0.0]


def _throttle(min_interval: float) -> None:
    wait = _last_call[0] + min_interval - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def _split(raw: pd.DataFrame, tickers: list[str], wert: bool = False) -> dict[str, pd.DataFrame]:
    """Antwort von Yahoo in eine Tabelle je Titel zerlegen. wert: siehe download."""
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    multi = isinstance(raw.columns, pd.MultiIndex)
    for t in tickers:
        try:
            g = raw[t] if multi else raw
        except KeyError:
            continue
        g = g.rename(columns=str.lower)
        cols = [c for c in ("open", "high", "low", "close", "volume") if c in g.columns]
        if len(cols) < 5:
            continue
        if wert and "adj close" in g.columns:
            g, cols = g.rename(columns={"adj close": "wert"}), cols + ["wert"]
        g = g[cols].dropna(subset=["open", "high", "low", "close"])
        g = g[(g["high"] > 0) & (g["low"] > 0)]
        if not g.empty:
            out[t] = g.astype(float)
    return out


def download(tickers: list[str], interval: str = "1d", period: str | None = None, start: str | None = None,
             min_interval: float = MIN_INTERVAL, wert: bool = False) -> dict[str, pd.DataFrame]:
    """Ein gebuendelter Abruf. Tageskerzen: Index = Datum (naiv). Intraday: Index = Startzeit in ET.
    wert=True: zusaetzliche Spalte `wert` mit dem Schlusskurs, in den Yahoo die Ausschuettungen eingerechnet hat ('Adj Close')."""
    import yfinance as yf  # erst hier, damit Tests ohne Netz laufen

    _throttle(min_interval)
    kw = dict(interval=interval, group_by="ticker", auto_adjust=False, actions=False, progress=False,
              threads=True)
    if start:
        kw["start"] = start
    else:
        kw["period"] = period or "1y"
    raw = yf.download(tickers, **kw)
    data = _split(raw, tickers, wert)
    if not data:
        raise RuntimeError(f"Yahoo lieferte keine Daten ({interval}, {len(tickers)} Ticker)")
    for t, g in data.items():
        idx = pd.DatetimeIndex(g.index)
        if interval == "1d":
            if idx.tz is not None:
                idx = idx.tz_localize(None)
            g.index = idx.normalize()
        else:
            g.index = (idx.tz_localize("UTC") if idx.tz is None else idx).tz_convert(ET)
        data[t] = g[~g.index.duplicated(keep="last")].sort_index()
    return data


def drop_unfinished_daily(data: dict[str, pd.DataFrame], final_day: date) -> dict[str, pd.DataFrame]:
    """Tageskerzen nach dem letzten abgeschlossenen Handelstag entfernen (laufender Tag)."""
    cut = pd.Timestamp(final_day)
    return {s: g[g.index <= cut] for s, g in data.items()}


def completed_intraday(g: pd.DataFrame, now_utc: datetime | None = None, bar_min: int = 5) -> pd.DataFrame:
    """Nur abgeschlossene 5m-Kerzen (Startzeit + 5 Minuten <= jetzt)."""
    n = now_et(now_utc)
    return g[g.index + pd.Timedelta(minutes=bar_min) <= n]
