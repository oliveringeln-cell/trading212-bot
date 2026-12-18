"""Daten-Lader der Testumgebung. Alles landet lokal in data/lab/lab.db (SQLite, nicht im Repo).

Was geladen wird:
  - 1-Minuten-Kerzen der US-Watchlist plus SPY, mindestens die letzten 3 Monate.
    Quelle 1: Alpaca Market Data (kostenlos, IEX-Feed), Schluessel ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY in .env.
    Rueckfall ohne Schluessel: Yahoo (1 Min. nur ~30 Tage, dazu 5 Min. fuer 60 Tage).
  - Tageskerzen der Watchlist plus ^GSPC und SPY ab 2015 (mindestens 1 Jahr): aus dem Datenhub
    (data/datahub.db), wenn er genug hat, sonst Yahoo.
  - EUR/USD (Yahoo EURUSD=X): Tageskerzen 2 Jahre und Stundenkerzen der letzten 3 Monate.

Abrufe sind gedrosselt und wiederaufnehmbar: Jede Seite wird sofort gespeichert, ein neuer Lauf macht dort
weiter, wo die Daten je Titel aufhoeren. Vorhandene Kerzen werden nur ueberschrieben, nie geloescht.
IEX-Hinweis: Der kostenlose Feed zeigt nur Umsaetze an der Boerse IEX (wenige % des Volumens).
Kurse passen, Volumen ist klein. Volumen-Filter rechnen relativ zur eigenen Historie und bleiben vergleichbar.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from sim import marketdata as md

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "lab" / "lab.db"
ALPACA_URL = "https://data.alpaca.markets/v2/stocks/bars"
ALPACA_PAUSE_S = 0.35           # kostenloser Plan: 200 Abrufe je Minute, wir bleiben bei ~170
YAHOO_PAUSE_S = 2.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars(
  symbol TEXT NOT NULL, interval TEXT NOT NULL, ts INTEGER NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL, source TEXT NOT NULL,
  PRIMARY KEY(symbol, interval, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ladelog(
  id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT, quelle TEXT, symbol TEXT, interval TEXT, zeilen INTEGER, fehler TEXT
);
"""


def log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)


def verbindung(db: Path | None = None) -> sqlite3.Connection:
    p = Path(db or DB)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=60)
    con.executescript(SCHEMA)
    return con


def speichern(con, symbol: str, interval: str, df: pd.DataFrame, source: str) -> int:
    """Kerzen speichern (Index tz-aware oder Datum). ts = Unix-Sekunden UTC der Startzeit."""
    if df is None or df.empty:
        return 0
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    ts = idx.tz_convert("UTC").asi8 // 10**9
    rows = [(symbol, interval, int(t), float(r.open), float(r.high), float(r.low), float(r.close),
             float(r.volume) if r.volume == r.volume else 0.0, source)
            for t, r in zip(ts, df[["open", "high", "low", "close", "volume"]].itertuples(index=False))]
    con.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    return len(rows)


def _ladelog(con, quelle, symbol, interval, zeilen, fehler=""):
    con.execute("INSERT INTO ladelog(zeit, quelle, symbol, interval, zeilen, fehler) VALUES (?,?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), quelle, symbol, interval, zeilen, fehler))
    con.commit()


def lesen(symbols: Iterable[str] | None, interval: str, von: str | None = None, bis: str | None = None,
          db: Path | None = None) -> dict[str, pd.DataFrame]:
    """Kerzen aus der lokalen Datenbank. Tageskerzen: Index = Datum, sonst Startzeit in ET."""
    con = verbindung(db)
    q = "SELECT symbol, ts, open, high, low, close, volume FROM bars WHERE interval=?"
    args: list = [interval]
    if von:
        q += " AND ts>=?"; args.append(int(pd.Timestamp(von, tz="UTC").timestamp()))
    if bis:
        q += " AND ts<?"; args.append(int(pd.Timestamp(bis, tz="UTC").timestamp()))
    syms = list(symbols) if symbols is not None else None
    if syms:
        q += f" AND symbol IN ({','.join('?' * len(syms))})"; args += syms
    raw = pd.read_sql(q + " ORDER BY symbol, ts", con, params=args)
    con.close()
    out = {}
    for s, g in raw.groupby("symbol"):
        idx = pd.to_datetime(g["ts"], unit="s", utc=True)
        g = g[["open", "high", "low", "close", "volume"]].set_axis(idx)
        if interval == "1d":
            g.index = g.index.tz_convert(None).normalize()
        else:
            g.index = g.index.tz_convert(md.ET)
        out[s] = g[~g.index.duplicated(keep="last")].astype(float)
    return out


# ---------------------------------------------------------------------------
# Alpaca
def alpaca_schluessel() -> tuple[str, str] | None:
    """Liest nur die beiden ALPACA_*-Variablen (Umgebung oder .env), sonst nichts aus der .env."""
    kid, sec = os.environ.get("ALPACA_API_KEY_ID", ""), os.environ.get("ALPACA_API_SECRET_KEY", "")
    envf = ROOT / ".env"
    if (not kid or not sec) and envf.exists():
        for line in envf.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k == "ALPACA_API_KEY_ID" and not kid:
                kid = v
            elif k == "ALPACA_API_SECRET_KEY" and not sec:
                sec = v
    return (kid, sec) if kid and sec else None


def _letzter_ts(con, symbol: str, interval: str, source: str | None = None) -> int | None:
    q, a = "SELECT MAX(ts) FROM bars WHERE symbol=? AND interval=?", [symbol, interval]
    if source:
        q += " AND source=?"; a.append(source)
    r = con.execute(q, a).fetchone()
    return r[0] if r and r[0] else None


def _erster_ts(con, symbol: str, interval: str, source: str) -> int | None:
    r = con.execute("SELECT MIN(ts) FROM bars WHERE symbol=? AND interval=? AND source=?",
                    (symbol, interval, source)).fetchone()
    return r[0] if r and r[0] else None


def alpaca_minuten(con, symbols: list[str], tage: int, schluessel: tuple[str, str]) -> int:
    """1-Minuten-Kerzen je Titel seitenweise laden. Wiederaufnahme: ab der letzten gespeicherten Kerze."""
    import httpx

    kid, sec = schluessel
    head = {"APCA-API-KEY-ID": kid, "APCA-API-SECRET-KEY": sec}
    start_soll = datetime.now(timezone.utc) - timedelta(days=tage)
    ende = datetime.now(timezone.utc) - timedelta(minutes=16)       # kostenloser Plan: nicht die letzten 15 Min.
    gesamt = 0
    with httpx.Client(timeout=30) as cli:
        for n, s in enumerate(symbols, 1):
            erster, letzter = _erster_ts(con, s, "1m", "alpaca"), _letzter_ts(con, s, "1m", "alpaca")
            if erster and erster <= start_soll.timestamp() + 86400 * 3 and letzter:
                start = datetime.fromtimestamp(letzter + 60, timezone.utc)      # nur Neues nachladen
            else:
                start = start_soll
            token, zeilen, versuch = None, 0, 0
            while True:
                par = {"symbols": s, "timeframe": "1Min", "start": start.isoformat().replace("+00:00", "Z"),
                       "end": ende.isoformat().replace("+00:00", "Z"), "limit": 10000, "feed": "iex",
                       "adjustment": "split", "sort": "asc"}
                if token:
                    par["page_token"] = token
                time.sleep(ALPACA_PAUSE_S)
                try:
                    r = cli.get(ALPACA_URL, params=par, headers=head)
                    if r.status_code == 429:
                        raise RuntimeError("HTTP 429 (zu viele Abrufe)")
                    r.raise_for_status()
                except Exception as e:
                    versuch += 1
                    if versuch > 5:
                        _ladelog(con, "alpaca", s, "1m", zeilen, str(e)[:200])
                        log(f"  {s}: abgebrochen nach 5 Fehlversuchen ({e}); naechster Lauf macht weiter")
                        break
                    time.sleep(min(60, 5 * 2 ** versuch))
                    continue
                versuch = 0
                js = r.json()
                bars = (js.get("bars") or {}).get(s) or []
                if bars:
                    df = pd.DataFrame(bars)
                    df.index = pd.to_datetime(df["t"], utc=True)
                    df = df.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
                    zeilen += speichern(con, s, "1m", df, "alpaca")
                token = js.get("next_page_token")
                if not token:
                    break
            _ladelog(con, "alpaca", s, "1m", zeilen)
            gesamt += zeilen
            log(f"  Alpaca 1m {n}/{len(symbols)} {s}: {zeilen} neue Kerzen")
    return gesamt


# ---------------------------------------------------------------------------
# Yahoo (Rueckfall)
def yahoo_minuten(con, symbols: list[str]) -> int:
    """Yahoo: 1 Min. fuer die letzten ~29 Tage (in 7-Tage-Stuecken), 5 Min. fuer 60 Tage."""
    gesamt = 0
    jetzt = datetime.now(timezone.utc)
    grenze = jetzt - timedelta(days=29)          # Yahoo liefert 1 Min. nur fuer die letzten 30 Tage
    for k in range(4, -1, -1):                   # aelteste Stuecke zuerst, je hoechstens 7 Tage
        b = jetzt - timedelta(days=7 * k)
        a = max(b - timedelta(days=7), grenze)
        if a >= b:
            continue
        try:
            import yfinance as yf
            time.sleep(YAHOO_PAUSE_S)
            raw = yf.download(symbols, start=a, end=b,
                              interval="1m", group_by="ticker", auto_adjust=False, progress=False, threads=True)
            data = md._split(raw, symbols)
        except Exception as e:
            _ladelog(con, "yahoo", "*", "1m", 0, str(e)[:200]); log(f"  Yahoo 1m Stueck {k}: {e}"); continue
        for s, g in data.items():
            gesamt += speichern(con, s, "1m", g, "yahoo")
        log(f"  Yahoo 1m Stueck {a:%m-%d} bis {b:%m-%d}: {len(data)} Titel")
    try:
        d5 = md.download(symbols, "5m", period="60d", min_interval=YAHOO_PAUSE_S)
        for s, g in d5.items():
            gesamt += speichern(con, s, "5m", g, "yahoo")
        log(f"  Yahoo 5m 60 Tage: {len(d5)} Titel")
    except Exception as e:
        _ladelog(con, "yahoo", "*", "5m", 0, str(e)[:200]); log(f"  Yahoo 5m: {e}")
    return gesamt


def tageskerzen(con, symbols: list[str], start: str = "2015-06-01") -> str:
    """Tageskerzen: Datenhub (nur lesen), wenn er mindestens 1 Jahr fuer die meisten Titel hat, sonst Yahoo."""
    hub = ROOT / "data" / "datahub.db"
    if hub.exists():
        try:
            h = sqlite3.connect(f"file:{hub}?mode=ro", uri=True)
            raw = pd.read_sql("SELECT symbol, ts, open, high, low, close, volume FROM bars WHERE interval='1d'", h)
            h.close()
            n_ok = sum(1 for s, g in raw.groupby("symbol") if s in symbols and len(g) >= 250)
            if n_ok >= 0.8 * len(symbols):
                for s, g in raw.groupby("symbol"):
                    g = g.set_axis(pd.to_datetime(g["ts"], unit="s", utc=True))
                    speichern(con, s, "1d", g, "datahub")
                log(f"  Tageskerzen aus dem Datenhub: {raw.symbol.nunique()} Titel")
                return "datahub"
        except Exception as e:
            log(f"  Datenhub nicht lesbar ({e}), nehme Yahoo")
    data = md.download(symbols, "1d", start=start, min_interval=YAHOO_PAUSE_S)
    for s, g in data.items():
        speichern(con, s, "1d", g.tz_localize("UTC") if g.index.tz is None else g, "yahoo")
    log(f"  Tageskerzen von Yahoo: {len(data)} Titel ab {start}")
    return "yahoo"


def eurusd(con) -> None:
    for interval, period in (("1d", "2y"), ("1h", "95d")):
        try:
            d = md.download(["EURUSD=X"], interval, period=period, min_interval=YAHOO_PAUSE_S)
            g = d.get("EURUSD=X")
            if g is not None:
                if interval == "1d":
                    g = g.tz_localize("UTC")
                speichern(con, "EURUSD", interval, g, "yahoo")
                log(f"  EUR/USD {interval}: {len(g)} Kerzen")
        except Exception as e:
            log(f"  EUR/USD {interval}: {e}")


def laden(tage: int = 95, quelle: str = "auto") -> dict:
    """Alles laden. quelle: 'auto' (Alpaca, wenn Schluessel da, sonst Yahoo), 'alpaca', 'yahoo'."""
    uni = md.us_universe()
    con = verbindung()
    key = alpaca_schluessel()
    info = {"minuten_quelle": None}
    if quelle in ("auto", "alpaca") and key:
        log(f"1-Minuten-Kerzen von Alpaca (IEX), {tage} Tage, {len(uni) + 1} Titel")
        alpaca_minuten(con, uni + ["SPY"], tage, key)
        info["minuten_quelle"] = "alpaca"
    elif quelle == "alpaca":
        raise SystemExit("Kein Alpaca-Schluessel (ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY in .env)")
    else:
        log("Kein Alpaca-Schluessel: Rueckfall Yahoo (1 Min. ~30 Tage, 5 Min. 60 Tage)")
        yahoo_minuten(con, uni + ["SPY", md.INDEX_SYMBOL])
        info["minuten_quelle"] = "yahoo"
    log("Tageskerzen")
    info["tage_quelle"] = tageskerzen(con, uni + [md.INDEX_SYMBOL, "SPY"])
    log("EUR/USD")
    eurusd(con)
    info.update(bestand(con))
    con.close()
    return info


def bestand(con=None) -> dict:
    """Was liegt lokal: je Intervall Titel, Kerzen, erster und letzter Tag."""
    own = con is None
    con = con or verbindung()
    rows = con.execute("SELECT interval, source, COUNT(DISTINCT symbol), COUNT(*), MIN(ts), MAX(ts) FROM bars "
                       "GROUP BY interval, source").fetchall()
    if own:
        con.close()
    out = {}
    for iv, src, ns, n, a, b in rows:
        out[f"{iv}/{src}"] = dict(titel=ns, kerzen=n, von=str(datetime.fromtimestamp(a, timezone.utc).date()),
                                  bis=str(datetime.fromtimestamp(b, timezone.utc).date()))
    return out


def minuten(symbols=None, von=None, bis=None) -> tuple[dict[str, pd.DataFrame], str]:
    """Beste vorhandene Intraday-Daten: 1 Min. (Alpaca oder Yahoo), sonst 5 Min."""
    d = lesen(symbols, "1m", von, bis)
    if d:
        return d, "1m"
    return lesen(symbols, "5m", von, bis), "5m"


def zu_5min(g: pd.DataFrame) -> pd.DataFrame:
    """1-Minuten-Kerzen zu 5-Minuten-Kerzen (fuer die ORB-Taktik), nur Handelszeit 9:30-16:00 ET."""
    g = g.between_time("09:30", "15:59")
    r = g.resample("5min", label="left", closed="left")
    out = pd.DataFrame({"open": r["open"].first(), "high": r["high"].max(), "low": r["low"].min(),
                        "close": r["close"].last(), "volume": r["volume"].sum()})
    return out.dropna(subset=["open", "close"])
