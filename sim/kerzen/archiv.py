"""Kerzen-Archiv: ab jetzt selbst Kurse aufnehmen und dauerhaft speichern (Auftrag Oliver 2026-12-19).

  python -m sim.kerzen holen        alles abrufen, was ohne Schluessel geht (Yahoo, Wikipedia), wiederholbar
  python -m sim.kerzen bestand      was liegt im Archiv

Datenbank: eigene SQLite-Datei, Pfad aus der Umgebungsvariable KERZEN_DB, sonst data/kerzen/kerzen.db
(nicht im Repo). Es wird nie etwas geloescht; ein spaeterer Abruf derselben Kerze ersetzt sie (die spaetere ist
endgueltiger). Unfertige Kerzen (Ende in der Zukunft) werden nicht gespeichert.

Was geholt wird (Yahoo, nur regulaere Handelszeit, Kurse nicht dividendenbereinigt, Splits bereinigt wie Yahoo):
  - Kern (Watchlist + Index, ETFs, Hebel-ETFs, Waehrung, siehe KERN_EXTRA):
      1m  so weit Yahoo reicht (rund 30 Tage), je Lauf nur ab der letzten gespeicherten Kerze
      5m  60 Tage, 1h 730 Tage, 1d ab 1990
  - S&P-500-Mitglieder von heute: 1d ab 2000 (breiteres Universum, weniger Survivorship-Bias als die Watchlist)
  - S&P-500-Mitgliederliste und Aenderungsliste von Wikipedia (Tabelle `mitglieder`, je Abruf ein Stand)
Damit ist das Archiv luecken-los, solange der Sammler mindestens alle rund 25 Tage laeuft.
Nicht frei abrufbar: Geld/Brief-Spannen (bid/ask) und die Kosten bei Trading 212, aeltere 1m-Kerzen
(Alpaca-Schluessel noetig), Kurse von Titeln, die nicht mehr existieren.
Kein Broker, keine Orders, kein .env.
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from sim import marketdata as md

ROOT = Path(__file__).resolve().parents[2]
PAUSE_S = 2.0
STUECK = 25                      # Titel je Yahoo-Abruf

# Index, Index-ETFs (USD und EUR/UCITS), Hebel-ETFs (fuer spaetere Hebel-Fragen), Volatilitaet, Waehrung
KERN_EXTRA = ["^GSPC", "^NDX", "^SP500TR", "^VIX", "^GDAXI", "SPY", "QQQ", "IWM",
              "SXR8.DE", "SXRV.DE", "EUNL.DE", "CSPX.L", "CNDX.L",
              "SSO", "QLD", "TQQQ", "UPRO", "LQQ.PA", "CL2.PA",
              "EURUSD=X"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS kerzen(
  symbol TEXT NOT NULL, intervall TEXT NOT NULL, quelle TEXT NOT NULL, ts INTEGER NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL, geholt INTEGER,
  PRIMARY KEY(symbol, intervall, quelle, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS mitglieder(
  stand TEXT NOT NULL, art TEXT NOT NULL, inhalt TEXT NOT NULL, PRIMARY KEY(stand, art)
);
CREATE TABLE IF NOT EXISTS laeufe(
  id INTEGER PRIMARY KEY AUTOINCREMENT, start TEXT, ende TEXT, kerzen INTEGER, fehler TEXT
);
"""
SEKUNDEN = {"1m": 60, "5m": 300, "1h": 3600, "1d": 86400}
# erster Lauf: so weit zurueck wie Yahoo erlaubt; spaeter ab der letzten Kerze (mit etwas Ueberlappung)
GRENZE_TAGE = {"1m": 29, "5m": 59, "1h": 729}


def db_pfad() -> Path:
    return Path(os.environ.get("KERZEN_DB") or ROOT / "data" / "kerzen" / "kerzen.db")


def verbindung(db: Path | None = None) -> sqlite3.Connection:
    p = Path(db or db_pfad())
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=60)
    con.executescript(SCHEMA)
    return con


def log(msg: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def speichern(con, symbol: str, intervall: str, df: pd.DataFrame, quelle: str = "yahoo",
              jetzt: datetime | None = None) -> int:
    """Fertige Kerzen speichern. ts = Startzeit in Unix-Sekunden UTC (Tageskerzen: Datum 00:00 UTC)."""
    if df is None or df.empty:
        return 0
    jetzt = jetzt or datetime.now(timezone.utc)
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    ts = idx.tz_convert("UTC").asi8 // 10**9
    if intervall != "1d":
        fertig = ts + SEKUNDEN[intervall] <= int(jetzt.timestamp())
    else:
        fertig = ts < int(pd.Timestamp(jetzt).tz_convert("UTC").normalize().timestamp())   # heute: noch offen
    geholt = int(jetzt.timestamp())
    rows = [(symbol, intervall, quelle, int(t), float(r.open), float(r.high), float(r.low), float(r.close),
             float(r.volume) if r.volume == r.volume else 0.0, geholt)
            for t, ok, r in zip(ts, fertig, df[["open", "high", "low", "close", "volume"]].itertuples(index=False))
            if ok]
    con.executemany("INSERT OR REPLACE INTO kerzen VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    return len(rows)


def lesen(symbols, intervall: str, von: str | None = None, bis: str | None = None, quelle: str = "yahoo",
          db: Path | None = None) -> dict[str, pd.DataFrame]:
    """Kerzen aus dem Archiv. Tageskerzen: Index = Datum, sonst Startzeit in ET."""
    con = verbindung(db)
    q, a = "SELECT symbol, ts, open, high, low, close, volume FROM kerzen WHERE intervall=? AND quelle=?", [intervall, quelle]
    if von:
        q += " AND ts>=?"; a.append(int(pd.Timestamp(von, tz="UTC").timestamp()))
    if bis:
        q += " AND ts<?"; a.append(int(pd.Timestamp(bis, tz="UTC").timestamp()))
    syms = list(symbols) if symbols is not None else None
    if syms:
        q += f" AND symbol IN ({','.join('?' * len(syms))})"; a += syms
    raw = pd.read_sql(q + " ORDER BY symbol, ts", con, params=a)
    con.close()
    out = {}
    for s, g in raw.groupby("symbol"):
        idx = pd.to_datetime(g["ts"], unit="s", utc=True)
        g = g[["open", "high", "low", "close", "volume"]].set_axis(idx).astype(float)
        g.index = g.index.tz_convert(None).normalize() if intervall == "1d" else g.index.tz_convert(md.ET)
        out[s] = g
    return out


def _letzte(con, intervall: str, symbols: list[str]) -> dict[str, int]:
    """Letzte gespeicherte Kerze je Titel (Titel ohne Kerzen fehlen)."""
    q = (f"SELECT symbol, MAX(ts) FROM kerzen WHERE intervall=? AND quelle='yahoo' "
         f"AND symbol IN ({','.join('?' * len(symbols))}) GROUP BY symbol")
    return dict(con.execute(q, [intervall, *symbols]).fetchall())


def _yahoo(symbols: list[str], intervall: str, start: datetime | None = None, ende: datetime | None = None,
           period: str | None = None) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    time.sleep(PAUSE_S)
    kw = dict(interval=intervall, group_by="ticker", auto_adjust=False, actions=False, progress=False,
              threads=True, prepost=False)
    if period:
        kw["period"] = period
    else:
        kw["start"], kw["end"] = start, ende
    raw = yf.download(symbols, **kw)
    return md._split(raw, symbols)


def abschnitte(start: datetime, ende: datetime, tage: int) -> list[tuple[datetime, datetime]]:
    """Zeitraum in Stuecke von hoechstens `tage` Tagen (Yahoo: 1m nur 8 Tage je Abruf)."""
    out, a = [], start
    while a < ende:
        b = min(a + timedelta(days=tage), ende)
        out.append((a, b))
        a = b
    return out


def hole_intervall(con, symbols: list[str], intervall: str, fehler: list[str],
                   jetzt: datetime | None = None) -> int:
    jetzt = jetzt or datetime.now(timezone.utc)
    n = 0
    gruppen = []
    for i in range(0, len(symbols), STUECK):
        teil = symbols[i:i + STUECK]
        lz = _letzte(con, intervall, teil)
        if lz:
            gruppen.append(([s for s in teil if s in lz], min(lz.values())))
        neu = [s for s in teil if s not in lz]
        if neu:
            gruppen.append((neu, None))                      # neue Titel: voller Abruf
    for teil, letzte in gruppen:
        try:
            if intervall == "1d":
                stuecke = [(datetime(1990, 1, 1, tzinfo=timezone.utc) if letzte is None
                            else datetime.fromtimestamp(letzte, timezone.utc) - timedelta(days=10), jetzt + timedelta(days=1))]
            else:
                grenze = jetzt - timedelta(days=GRENZE_TAGE[intervall])
                a = grenze if letzte is None else max(grenze, datetime.fromtimestamp(letzte, timezone.utc) - timedelta(hours=2))
                stuecke = abschnitte(a, jetzt, 7 if intervall == "1m" else 58)
            for a, b in stuecke:
                try:
                    data = _yahoo(teil, intervall, a, b)
                except Exception as e:                       # leeres Stueck (z. B. Feiertage) ist kein Abbruch
                    fehler.append(f"{intervall} {teil[0]}.. {a:%Y-%m-%d}: {str(e)[:120]}")
                    continue
                for s, g in data.items():
                    n += speichern(con, s, intervall, g, "yahoo", jetzt)
        except Exception as e:
            fehler.append(f"{intervall} {teil[0]}..: {str(e)[:150]}")
            log(f"  Fehler {intervall} {teil[0]}..: {e}")
    log(f"  {intervall}: {n} Kerzen gespeichert ({len(symbols)} Titel)")
    return n


def sp500_mitglieder(con, fehler: list[str]) -> list[str]:
    """Aktuelle S&P-500-Liste und Aenderungsliste von Wikipedia. Gibt die Yahoo-Symbole zurueck."""
    import httpx
    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    try:
        r = httpx.get(url, headers={"User-Agent": "kerzen-archiv/1.0"}, timeout=30, follow_redirects=True)
        r.raise_for_status()
        tabs = pd.read_html(io.StringIO(r.text))
    except Exception as e:
        fehler.append(f"wikipedia: {str(e)[:150]}")
        log(f"  Wikipedia nicht erreichbar: {e}")
        return []
    stand = datetime.now(timezone.utc).date().isoformat()
    aktuell, aenderungen = tabs[0], tabs[1] if len(tabs) > 1 else pd.DataFrame()
    for art, t in (("aktuell", aktuell), ("aenderungen", aenderungen)):
        t = t.copy()
        t.columns = [" | ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns]
        con.execute("INSERT OR REPLACE INTO mitglieder VALUES (?,?,?)", (stand, art, t.to_json(orient="records")))
    con.commit()
    syms = [str(s).replace(".", "-") for s in aktuell.iloc[:, 0].tolist()]
    log(f"  S&P-500-Liste: {len(syms)} Titel, {len(aenderungen)} Aenderungen")
    return syms


def holen(db: Path | None = None) -> dict:
    t0 = datetime.now(timezone.utc)
    con = verbindung(db)
    fehler: list[str] = []
    kern = list(dict.fromkeys(md.us_universe() + KERN_EXTRA))
    log(f"Kerzen-Archiv {db or db_pfad()}: Kern {len(kern)} Titel")
    n = 0
    for iv in ("1m", "5m", "1h", "1d"):
        n += hole_intervall(con, kern, iv, fehler)
    sp = [s for s in sp500_mitglieder(con, fehler) if s not in kern]
    if sp:
        n += hole_intervall(con, sp, "1d", fehler)
    con.execute("INSERT INTO laeufe(start, ende, kerzen, fehler) VALUES (?,?,?,?)",
                (t0.isoformat(timespec="seconds"), datetime.now(timezone.utc).isoformat(timespec="seconds"), n,
                 json.dumps(fehler, ensure_ascii=False)))
    con.commit()
    out = dict(kerzen_neu=n, fehler=fehler, bestand=bestand(con))
    con.close()
    return out


def bestand(con=None) -> dict:
    eigen = con is None
    con = con or verbindung()
    rows = con.execute("SELECT intervall, quelle, COUNT(DISTINCT symbol), COUNT(*), MIN(ts), MAX(ts) FROM kerzen "
                       "GROUP BY intervall, quelle").fetchall()
    letzter = con.execute("SELECT start, kerzen, fehler FROM laeufe ORDER BY id DESC LIMIT 1").fetchone()
    if eigen:
        con.close()
    out = {f"{iv}/{q}": dict(titel=ns, kerzen=n, von=str(datetime.fromtimestamp(a, timezone.utc))[:16],
                             bis=str(datetime.fromtimestamp(b, timezone.utc))[:16])
           for iv, q, ns, n, a, b in rows}
    if letzter:
        out["letzter_lauf"] = dict(start=letzter[0], kerzen=letzter[1], fehler=len(json.loads(letzter[2] or "[]")))
    return out
