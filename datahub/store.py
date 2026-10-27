"""SQLite-Speicher des Daten-Hubs (Kerzen, Abruf-Protokoll, Job-Zustand)."""
from __future__ import annotations

import sqlite3
import threading
import time
from typing import Iterable, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars(
  symbol TEXT NOT NULL, interval TEXT NOT NULL, ts INTEGER NOT NULL,
  open REAL, high REAL, low REAL, close REAL, adj_close REAL, volume REAL,
  source TEXT NOT NULL, fetched_at INTEGER NOT NULL,
  PRIMARY KEY(symbol, interval, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fetch_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, interval TEXT, source TEXT,
  started_at INTEGER, ok INTEGER, rows INTEGER, error TEXT
);
CREATE INDEX IF NOT EXISTS ix_log ON fetch_log(started_at);
CREATE TABLE IF NOT EXISTS job_state(name TEXT PRIMARY KEY, last_run INTEGER, last_ok INTEGER, note TEXT);
"""


class Store:
    def __init__(self, path: str):
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        self.db.executescript(SCHEMA)
        self.db.commit()

    def upsert_bars(self, symbol: str, interval: str, rows: Iterable[tuple], source: str) -> int:
        """rows: (ts, open, high, low, close, adj_close, volume). Gibt die Anzahl geschriebener Zeilen zurueck."""
        now = int(time.time())
        data = [(symbol, interval, int(r[0]), r[1], r[2], r[3], r[4], r[5], r[6], source, now) for r in rows]
        if not data:
            return 0
        with self._lock:
            self.db.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?,?)", data)
            self.db.commit()
        return len(data)

    def count(self, symbol: str, interval: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM bars WHERE symbol=? AND interval=?", (symbol, interval)).fetchone()[0]

    def span(self, symbol: str, interval: str) -> tuple[Optional[int], Optional[int]]:
        r = self.db.execute("SELECT MIN(ts), MAX(ts) FROM bars WHERE symbol=? AND interval=?", (symbol, interval)).fetchone()
        return r[0], r[1]

    def read_bars(self, symbol: str, interval: str, limit: Optional[int] = None) -> list[tuple]:
        q = ("SELECT ts, open, high, low, close, adj_close, volume, source, fetched_at FROM bars "
             "WHERE symbol=? AND interval=? ORDER BY ts DESC")
        if limit:
            q += f" LIMIT {int(limit)}"
        return list(reversed(self.db.execute(q, (symbol, interval)).fetchall()))

    def log_fetch(self, symbol: str, interval: str, source: str, started: int, ok: bool, rows: int, error: str = "") -> None:
        with self._lock:
            self.db.execute("INSERT INTO fetch_log(symbol,interval,source,started_at,ok,rows,error) VALUES (?,?,?,?,?,?,?)",
                            (symbol, interval, source, started, int(ok), rows, error[:300]))
            self.db.commit()

    def recent_errors(self, since: int) -> list[tuple]:
        return self.db.execute("SELECT symbol, interval, source, error, started_at FROM fetch_log "
                               "WHERE ok=0 AND started_at>=? ORDER BY started_at DESC LIMIT 50", (since,)).fetchall()

    def fetch_stats(self, since: int) -> tuple[int, int]:
        r = self.db.execute("SELECT SUM(ok), COUNT(*) FROM fetch_log WHERE started_at>=?", (since,)).fetchone()
        return int(r[0] or 0), int(r[1] or 0)

    def get_job(self, name: str) -> Optional[int]:
        r = self.db.execute("SELECT last_run FROM job_state WHERE name=?", (name,)).fetchone()
        return r[0] if r else None

    def set_job(self, name: str, ts: int, ok: bool, note: str = "") -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO job_state VALUES (?,?,?,?)", (name, ts, int(ok), note[:300]))
            self.db.commit()

    def jobs(self) -> list[tuple]:
        return self.db.execute("SELECT name, last_run, last_ok, note FROM job_state").fetchall()
