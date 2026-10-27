"""Daten-Hub: Jobs mit eigenem Takt (datahub.json), Backfill, Frische-Vertrag, Health."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from datahub.marketcal import is_bar_final
from datahub.sources import SourceError, YahooChart
from datahub.store import Store

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_CONFIG = {
    "db_path": "data/datahub.db",
    "request_interval_seconds": 1.0,
    "extra_symbols": [
        {"yf_symbol": "^GDAXI", "market": "EU", "name": "DAX"},
        {"yf_symbol": "^GSPC", "market": "US", "name": "S&P 500"},
        {"yf_symbol": "^STOXX50E", "market": "EU", "name": "Euro Stoxx 50"},
        {"yf_symbol": "EXS1.DE", "market": "EU", "name": "iShares Core DAX ETF"},
        {"yf_symbol": "EUNL.DE", "market": "EU", "name": "iShares Core MSCI World"},
        {"yf_symbol": "VUSA.DE", "market": "EU", "name": "Vanguard S&P 500"},
        {"yf_symbol": "SXR8.DE", "market": "EU", "name": "iShares Core S&P 500"},
    ],
    # Takt je Job in Minuten; daily_update holt nur Luecken/neue Tage (Range 1mo), backfill holt 10y einmalig.
    "jobs": {
        "daily_update": {"every_minutes": 60, "range": "1mo", "interval": "1d"},
        "intraday_5m": {"enabled": False, "every_minutes": 15, "range": "5d", "interval": "5m"},
    },
    "backfill": {"range": "10y", "interval": "1d"},
    "stale_after_hours_daily": 80,   # Wochenende + Feiertag toleriert
}


def load_config(path: Optional[str] = None) -> dict:
    p = Path(path) if path else ROOT / "datahub.json"
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if p.exists():
        user = json.loads(p.read_text())
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    else:
        p.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False))
    return cfg


class Hub:
    def __init__(self, cfg: Optional[dict] = None):
        self.cfg = cfg or load_config()
        db = Path(self.cfg["db_path"])
        if not db.is_absolute():
            db = ROOT / db
        db.parent.mkdir(parents=True, exist_ok=True)
        self.store = Store(str(db))
        self.yahoo = YahooChart(min_interval_seconds=self.cfg["request_interval_seconds"])
        self._dead: set[str] = set()

    def universe(self) -> list[dict]:
        wl = ROOT / "watchlist.json"
        items = json.loads(wl.read_text()) if wl.exists() else []
        out = [{"yf_symbol": i["yf_symbol"], "market": i.get("market", "EU"), "name": i.get("name", "")} for i in items]
        seen = {i["yf_symbol"] for i in out}
        out += [e for e in self.cfg["extra_symbols"] if e["yf_symbol"] not in seen]
        return out

    # ---- Abruf ----
    def fetch_symbol(self, symbol: str, interval: str, rng: str) -> int:
        started = int(time.time())
        try:
            rows = self.yahoo.fetch(symbol, interval, rng)
            n = self.store.upsert_bars(symbol, interval, rows, "yahoo")
            self.store.log_fetch(symbol, interval, "yahoo", started, True, n)
            return n
        except SourceError as exc:
            self.store.log_fetch(symbol, interval, "yahoo", started, False, 0, str(exc))
            if exc.permanent:
                self._dead.add(symbol)
            return -1

    def backfill(self, max_symbols: Optional[int] = None) -> dict:
        b = self.cfg["backfill"]
        done = failed = 0
        for u in self.universe():
            s = u["yf_symbol"]
            if self.store.count(s, b["interval"]) >= 250:  # schon genug Historie
                continue
            if max_symbols is not None and done + failed >= max_symbols:
                break
            if self.fetch_symbol(s, b["interval"], b["range"]) >= 0:
                done += 1
            else:
                failed += 1
        self.store.set_job("backfill", int(time.time()), failed == 0, f"ok={done} fail={failed}")
        return {"ok": done, "failed": failed}

    def run_job(self, name: str) -> dict:
        job = self.cfg["jobs"][name]
        ok = bad = 0
        for u in self.universe():
            if u["yf_symbol"] in self._dead:
                continue
            if self.fetch_symbol(u["yf_symbol"], job["interval"], job["range"]) >= 0:
                ok += 1
            else:
                bad += 1
        self.store.set_job(name, int(time.time()), bad == 0, f"ok={ok} fail={bad}")
        return {"ok": ok, "failed": bad}

    def due_jobs(self) -> list[str]:
        now = int(time.time())
        out = []
        for name, j in self.cfg["jobs"].items():
            if not j.get("enabled", True):
                continue
            last = self.store.get_job(name)
            if last is None or now - last >= j["every_minutes"] * 60:
                out.append(name)
        return out

    def tick(self) -> dict:
        """Ein Scheduler-Durchlauf: Backfill falls noetig, dann faellige Jobs."""
        res = {}
        if self.store.get_job("backfill") is None or any(
                self.store.count(u["yf_symbol"], self.cfg["backfill"]["interval"]) < 250
                for u in self.universe() if u["yf_symbol"] not in self._dead):
            res["backfill"] = self.backfill()
        for n in self.due_jobs():
            res[n] = self.run_job(n)
        return res

    # ---- Auslieferung mit Frische-Vertrag ----
    def get_bars(self, symbol: str, interval: str = "1d", limit: Optional[int] = None, market: str = "EU",
                 only_final: bool = True):
        """Gibt (DataFrame|None, meta) zurueck. meta: source, asof, fetched_at, age_hours, stale, last_bar_final."""
        import pandas as pd
        rows = self.store.read_bars(symbol, interval, limit)
        if not rows:
            return None, {"stale": True, "reason": "keine Daten"}
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "adj_close", "volume", "source", "fetched_at"])
        final = [is_bar_final(int(t), market, interval) for t in df["ts"]]
        if only_final:
            df = df[final]
            final = [True] * len(df)
            if df.empty:
                return None, {"stale": True, "reason": "keine abgeschlossenen Kerzen"}
        df.index = pd.to_datetime(df["ts"], unit="s", utc=True)
        last = df.iloc[-1]
        age_h = (time.time() - int(last["fetched_at"])) / 3600
        meta = {"source": last["source"], "asof": datetime.fromtimestamp(int(last["ts"]), timezone.utc).isoformat(),
                "fetched_at": int(last["fetched_at"]), "age_hours": round(age_h, 2),
                "stale": age_h > self.cfg["stale_after_hours_daily"] if interval == "1d" else age_h > 1,
                "last_bar_final": bool(final[-1])}
        return df[["open", "high", "low", "close", "adj_close", "volume"]], meta

    def health(self) -> dict:
        since = int(time.time()) - 86400
        ok, total = self.store.fetch_stats(since)
        stale = []
        uni = self.universe()
        for u in uni:
            _, m = self.get_bars(u["yf_symbol"], "1d", 5, u["market"])
            if m.get("stale"):
                stale.append(u["yf_symbol"])
        return {"symbols": len(uni), "fetch_ok_24h": ok, "fetch_total_24h": total,
                "success_rate": round(ok / total, 3) if total else None,
                "stale_symbols": stale, "dead_symbols": sorted(self._dead),
                "jobs": [{"name": n, "last_run": r, "ok": bool(o), "note": note} for n, r, o, note in self.store.jobs()]}
