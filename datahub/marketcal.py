"""Handelszeiten je Markt und Pruefung, ob eine Kerze abgeschlossen ("final") ist."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

# Markt -> (Zeitzone, Schluss Stunde, Schluss Minute)
MARKETS = {
    "EU": ("Europe/Berlin", 17, 30),     # Xetra
    "US": ("America/New_York", 16, 0),   # NYSE/Nasdaq
}
INTERVAL_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "1d": 86400}


def market_tz(market: str) -> ZoneInfo:
    return ZoneInfo(MARKETS.get(market, MARKETS["EU"])[0])


def is_bar_final(ts: int, market: str, interval: str, now_utc: Optional[datetime] = None,
                 grace_min: int = 10) -> bool:
    """True, wenn die Kerze mit Startzeit `ts` (Unix-Sekunden) vollstaendig ist."""
    now_utc = now_utc or datetime.now(timezone.utc)
    if interval != "1d":
        return ts + INTERVAL_SECONDS.get(interval, 300) <= now_utc.timestamp()
    tz_name, ch, cm = MARKETS.get(market, MARKETS["EU"])
    tz = ZoneInfo(tz_name)
    now = now_utc.astimezone(tz)
    bar_day = datetime.fromtimestamp(ts, tz).date()
    today = now.date()
    if bar_day < today:
        return True
    if bar_day > today:
        return False
    close_today = now.replace(hour=ch, minute=cm, second=0, microsecond=0)
    return (now - close_today).total_seconds() >= grace_min * 60
