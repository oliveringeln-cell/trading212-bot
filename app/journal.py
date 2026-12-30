"""
Trading-Journal: persistiert jeden vom Bot ausgeführten Trade in SQLite.

Schema (Tabelle "trades"):
  id, ticker, yf_symbol, quantity, entry_time, entry_price, entry_reason,
  exit_time, exit_price, exit_reason, status ("open"/"closed"),
  stop_loss, take_profit, pnl_abs, pnl_pct, t212_entry_order_id, t212_exit_order_id
"""
from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    yf_symbol TEXT NOT NULL,
    quantity REAL NOT NULL,
    entry_time TEXT NOT NULL,
    entry_price REAL NOT NULL,
    entry_reason TEXT,
    exit_time TEXT,
    exit_price REAL,
    exit_reason TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    stop_loss REAL,
    initial_stop_loss REAL,
    take_profit REAL,
    pnl_abs REAL,
    pnl_pct REAL,
    t212_entry_order_id TEXT,
    t212_exit_order_id TEXT
);
"""


class Journal:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        with self._connect() as conn:
            conn.execute(SCHEMA)
            conn.commit()
        self._migrate_add_initial_stop_loss()
        self._migrate_add_measure_columns()

    def _migrate_add_initial_stop_loss(self) -> None:
        """Migration fuer journal.db-Dateien von vor Einfuehrung des Breakeven-Stops:
        fuegt die Spalte initial_stop_loss nachtraeglich hinzu, falls sie noch fehlt."""
        with self._connect() as conn:
            cols = [row[1] for row in conn.execute("PRAGMA table_info(trades)").fetchall()]
            if "initial_stop_loss" not in cols:
                conn.execute("ALTER TABLE trades ADD COLUMN initial_stop_loss REAL")
                conn.commit()

    _MEASURE_COLUMNS = {
        "signal_price": "REAL",        # Kurs (Yahoo) zum Zeitpunkt des Kaufsignals
        "atr_at_entry": "REAL",
        "data_age_min": "REAL",        # Alter der letzten Kerze beim Einstieg (Verzoegerung der Kursdaten)
        "max_price": "REAL",           # hoechster Broker-Kurs waehrend des Trades
        "min_price": "REAL",           # tiefster Broker-Kurs waehrend des Trades
        "exit_signal_price": "REAL",   # Kurs, bei dem der Bot den Ausstieg ausgeloest hat
        "mfe_pct": "REAL",             # max. Buchgewinn in % (wie weit lief der Kurs fuer uns)
        "mae_pct": "REAL",             # max. Buchverlust in % (wie weit gegen uns)
        "exit_price_source": "TEXT",   # broker / kontostand / schaetzung
        "fx_rate": "REAL",             # Wechselkurs Aktie -> Konto beim Kauf (Rueckfall fuer die P&L beim Verkauf)
    }

    def _migrate_add_measure_columns(self) -> None:
        with self._connect() as conn:
            cols = [row[1] for row in conn.execute("PRAGMA table_info(trades)").fetchall()]
            for name, typ in self._MEASURE_COLUMNS.items():
                if name not in cols:
                    conn.execute(f"ALTER TABLE trades ADD COLUMN {name} {typ}")
            conn.commit()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def log_entry(self, *, ticker: str, yf_symbol: str, quantity: float, entry_price: float,
                  entry_reason: str, stop_loss: float, take_profit: float,
                  t212_entry_order_id: Optional[str], initial_stop_loss: Optional[float] = None,
                  signal_price: Optional[float] = None, atr_at_entry: Optional[float] = None,
                  data_age_min: Optional[float] = None, fx_rate: Optional[float] = None,
                  entry_time: Optional[str] = None) -> int:
        now = entry_time or datetime.now(timezone.utc).isoformat()      # entry_time: nur bei einem nachgetragenen Kauf
        # initial_stop_loss ist der Stop-Loss-Preis zum Einstiegszeitpunkt, unveraendert ueber
        # die Laufzeit des Trades - wird fuer die Breakeven-Stop-Logik gebraucht (RiskManager),
        # da `stop_loss` selbst spaeter vom Trailing-Stop ueberschrieben wird. Faellt auf
        # `stop_loss` zurueck, falls nicht explizit uebergeben.
        if initial_stop_loss is None:
            initial_stop_loss = stop_loss
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO trades
                   (ticker, yf_symbol, quantity, entry_time, entry_price, entry_reason,
                    status, stop_loss, initial_stop_loss, take_profit, t212_entry_order_id,
                    signal_price, atr_at_entry, data_age_min, max_price, min_price, fx_rate)
                   VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (ticker, yf_symbol, quantity, now, entry_price, entry_reason,
                 stop_loss, initial_stop_loss, take_profit, t212_entry_order_id,
                 signal_price, atr_at_entry, data_age_min, entry_price, entry_price, fx_rate),
            )
            conn.commit()
            return cur.lastrowid

    def log_exit(self, trade_id: int, *, exit_price: float, exit_reason: str,
                 t212_exit_order_id: Optional[str], round_trip_fee_pct: float = 0.0,
                 exit_signal_price: Optional[float] = None, exit_price_source: Optional[str] = None,
                 fx_rate: float = 1.0, teil: Optional[float] = None) -> float:
        """Schließt einen Trade im Journal ab und berechnet den NETTO-P&L, d.h. inklusive
        der geschätzten Trading212-Kosten. `round_trip_fee_pct` ist die geschätzte Gesamt-
        Gebühr in % (z.B. 0.30 für 2x 0.15% FX-Gebühr bei einer USD-Aktie auf einem
        EUR-Konto) - wird auf den Einstiegs-Gegenwert (entry_price * quantity) angewendet.
        Bei 0.0 (z.B. Instrument in Kontowährung) bleibt das P&L unveraendert brutto=netto.
        Gibt den berechneten Netto-P&L (pnl_abs) zurück, u.a. für Benachrichtigungen.
        teil: Nur so viele Stueck sind verkauft. Sie wandern in einen eigenen, geschlossenen Eintrag mit demselben Einstieg, der Rest
        bleibt offen. Beides geschieht in einem Schritt, ganz oder gar nicht. Sonst staenden nach einem Fehler dazwischen zwei offene
        Eintraege da, und der Stop im Markt spraenge zwischen ihren Mengen hin und her."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
            if teil is not None and (row is None or row["status"] != "open" or not 0 < teil < row["quantity"]):
                raise ValueError(f"Trade {trade_id} kann nicht um {teil} Stueck geteilt werden")
            if row is None:
                return 0.0
            if row["status"] != "open":
                return row["pnl_abs"] or 0.0      # schon geschlossen: den ersten Eintrag nicht ueberschreiben
            entry_price = row["entry_price"]
            quantity = row["quantity"] if teil is None else teil
            if teil is not None:
                spalten = [c for c in row.keys() if c != "id"]
                werte = [teil if c == "quantity" else row[c] for c in spalten]
                neu = conn.execute(f"INSERT INTO trades ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", werte).lastrowid
                conn.execute("UPDATE trades SET quantity = quantity - ? WHERE id = ?", (teil, trade_id))
                trade_id = neu
            # fx_rate: Instrument -> Kontowaehrung (1.0 = gleiche Waehrung). Preise sind in Instrumentenwaehrung,
            # P&L soll in Kontowaehrung stehen (z.B. USD-Aktie auf EUR-Konto).
            notional = entry_price * quantity * fx_rate
            fees_abs = notional * (round_trip_fee_pct / 100.0) if notional else 0.0
            pnl_abs = (exit_price - entry_price) * quantity * fx_rate - fees_abs
            pnl_pct = (pnl_abs / notional) * 100 if notional else 0.0
            if fees_abs:
                exit_reason = f"{exit_reason} | inkl. gesch. Trading212-Gebühr {fees_abs:.4f}€ ({round_trip_fee_pct:.2f}% Rundtrip)"
            now = datetime.now(timezone.utc).isoformat()
            mx = max(row["max_price"] or entry_price, exit_price)
            mn = min(row["min_price"] or entry_price, exit_price)
            mfe = (mx - entry_price) / entry_price * 100 if entry_price else None
            mae = (mn - entry_price) / entry_price * 100 if entry_price else None
            conn.execute(
                """UPDATE trades SET exit_time=?, exit_price=?, exit_reason=?, status='closed',
                   pnl_abs=?, pnl_pct=?, t212_exit_order_id=?, exit_signal_price=?, exit_price_source=?,
                   max_price=?, min_price=?, mfe_pct=?, mae_pct=? WHERE id=?""",
                (now, exit_price, exit_reason, pnl_abs, pnl_pct, t212_exit_order_id,
                 exit_signal_price, exit_price_source, mx, mn, mfe, mae, trade_id),
            )
            conn.commit()
            return pnl_abs

    def scale_trade(self, trade_id: int, faktor: float) -> None:
        """Aktiensplit: Aus 1 Stueck zu 1.500 werden z. B. 10 Stueck zu 150 (faktor = 10). Der Einsatz bleibt gleich."""
        if faktor <= 0:
            raise ValueError(f"Split-Faktor {faktor} ungueltig")
        with self._connect() as conn:
            conn.execute("""UPDATE trades SET quantity = quantity * :f, entry_price = entry_price / :f,
                            stop_loss = stop_loss / :f, initial_stop_loss = initial_stop_loss / :f, take_profit = take_profit / :f,
                            signal_price = signal_price / :f, max_price = max_price / :f, min_price = min_price / :f,
                            atr_at_entry = atr_at_entry / :f
                            WHERE id = :id AND status = 'open'""", {"f": faktor, "id": trade_id})
            conn.commit()

    def update_stop_loss(self, trade_id: int, new_stop_loss: float) -> None:
        """Für den Trailing-Stop: zieht den gespeicherten Stop-Loss eines offenen
        Trades nach, ohne sonst etwas am Trade zu verändern."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE trades SET stop_loss = ? WHERE id = ? AND status = 'open'",
                (new_stop_loss, trade_id),
            )
            conn.commit()

    def update_quantity(self, trade_id: int, quantity: float, entry_price: float) -> None:
        """Vom selben Kauf wurde nachtraeglich noch mehr ausgefuehrt: Menge und Durchschnittskurs anpassen."""
        with self._connect() as conn:
            conn.execute("UPDATE trades SET quantity = ?, entry_price = ? WHERE id = ? AND status = 'open'",
                         (quantity, entry_price, trade_id))
            conn.commit()

    def update_extremes(self, trade_id: int, price: float) -> None:
        """Merkt hoechsten/tiefsten Broker-Kurs eines offenen Trades (fuer MFE/MAE)."""
        with self._connect() as conn:
            conn.execute(
                """UPDATE trades SET
                   max_price = CASE WHEN max_price IS NULL OR ? > max_price THEN ? ELSE max_price END,
                   min_price = CASE WHEN min_price IS NULL OR ? < min_price THEN ? ELSE min_price END
                   WHERE id = ? AND status = 'open'""",
                (price, price, price, price, trade_id),
            )
            conn.commit()

    def get_breakdowns(self, since_trade_id: int = 0) -> dict:
        """Auswertung nach Einstiegsstunde (Ortszeit), Einstiegsart, Ausstiegsart, Ticker und
        letzte 7 Tage. Dient dem Dashboard und der wochenweisen Kontrolle."""
        from collections import defaultdict
        from datetime import timedelta
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo("Europe/Berlin")
        except Exception:
            tz = timezone.utc
        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM trades WHERE status='closed' AND pnl_abs IS NOT NULL AND id >= ? ORDER BY id",
                (since_trade_id,)).fetchall()]

        def agg(items):
            pn = [float(t["pnl_abs"]) for t in items]
            w = [x for x in pn if x > 0.005]
            l = [x for x in pn if x < -0.005]
            return {"n": len(pn), "wins": len(w), "losses": len(l),
                    "win_rate_pct": (len(w) / len(pn) * 100) if pn else None,
                    "avg_win": (sum(w) / len(w)) if w else 0.0,
                    "avg_loss": (sum(l) / len(l)) if l else 0.0,
                    "expectancy": (sum(pn) / len(pn)) if pn else 0.0,
                    "pnl": sum(pn)}

        def entry_type(t):
            r = t.get("entry_reason") or ""
            for key, label in (("Swing-Pullback", "Swing-Pullback"), ("Cross vor", "EMA-Cross"),
                               ("fast-EMA", "Rueckeroberung"), ("EMA-Bullish", "Crossover")):
                if r.startswith(key):
                    return label
            return "sonstige"

        def exit_type(t):
            r = t.get("exit_reason") or ""
            for key, label in (("Take-Profit", "Take-Profit"), ("Stop-Loss", "Stop-Loss"), ("Swing-Exit", "Trend-Exit (EMA)"), ("MACD", "MACD-Exit"),
                               ("Zwangs", "Zwangs-Exit"), ("RSI", "RSI-Gewinnmitnahme"), ("Abgleich", "Abgleich")):
                if key in r:
                    return label
            return "sonstige"

        def local_hour(t):
            try:
                return datetime.fromisoformat(t["entry_time"]).astimezone(tz).hour
            except Exception:
                return -1

        def group(keyfn):
            g = defaultdict(list)
            for t in rows:
                g[keyfn(t)].append(t)
            return {str(k): agg(v) for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}

        now = datetime.now(timezone.utc)
        week = [t for t in rows if t.get("exit_time") and datetime.fromisoformat(t["exit_time"]) >= now - timedelta(days=7)]
        spreads = [
            (t["entry_price"] - t["signal_price"]) / t["signal_price"] * 100
            for t in rows if t.get("signal_price")
        ]
        mfe = [t["mfe_pct"] for t in rows if t.get("mfe_pct") is not None]
        mae = [t["mae_pct"] for t in rows if t.get("mae_pct") is not None]
        ages = [t["data_age_min"] for t in rows if t.get("data_age_min") is not None]
        return {
            "all": agg(rows),
            "last_7_days": agg(week),
            "by_hour": {f"{int(k):02d}:00": v for k, v in group(local_hour).items() if k != "-1"},
            "by_entry_type": group(entry_type),
            "by_exit_type": group(exit_type),
            "by_ticker": group(lambda t: t["ticker"]),
            "measure": {
                "n_with_measure": len(mfe),
                "avg_entry_vs_signal_pct": (sum(spreads) / len(spreads)) if spreads else None,
                "avg_mfe_pct": (sum(mfe) / len(mfe)) if mfe else None,
                "avg_mae_pct": (sum(mae) / len(mae)) if mae else None,
                "avg_data_age_min": (sum(ages) / len(ages)) if ages else None,
            },
        }

    def get_open_trade_for_ticker(self, ticker: str) -> Optional[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM trades WHERE ticker = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
                (ticker,),
            ).fetchone()

    def get_last_exit_time(self, ticker: str) -> Optional[datetime]:
        """Zeitpunkt (UTC) des letzten Verkaufs dieses Tickers (fuer die Wiedereinstiegs-Sperre). Das ist nicht immer der Eintrag mit der
        hoechsten Nummer: Verkauft ein Mensch einen Teil, bekommt der einen neuen Eintrag, und der Rest geht erst spaeter raus."""
        with self._connect() as conn:
            rows = conn.execute("SELECT exit_time FROM trades WHERE ticker = ? AND status = 'closed'", (ticker,)).fetchall()
        zeiten = []
        for row in rows:
            try:
                dt = datetime.fromisoformat(row["exit_time"])
            except (TypeError, ValueError):      # leer oder unlesbar
                continue
            zeiten.append(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))
        return max(zeiten, default=None)

    def get_all_open_trades(self) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute("SELECT * FROM trades WHERE status = 'open'").fetchall()

    def get_trades(self, limit: int = 200, offset: int = 0) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM trades ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()

    def get_stats(self) -> dict:
        """Aggregierte Kennzahlen über alle geschlossenen Trades: Win-Rate, Ø Gewinn/Verlust,
        Profit-Faktor, Erwartungswert pro Trade und die dafür nötige Breakeven-Win-Rate
        (gleiche Logik wie die "Trading Profitability Table": bei einem Chance/Risiko-
        Verhältnis von z.B. 3:1 braucht es rechnerisch nur 25% Trefferquote zum Breakeven).
        Dient dazu, den tatsächlichen Trading-Erfolg objektiv zu verfolgen statt nur
        Bauchgefühl aus dem Journal abzulesen."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT pnl_abs FROM trades WHERE status = 'closed' AND pnl_abs IS NOT NULL"
            ).fetchall()

        pnls = [float(r["pnl_abs"]) for r in rows]
        total_closed = len(pnls)
        if total_closed == 0:
            return {
                "total_closed_trades": 0, "wins": 0, "losses": 0, "win_rate_pct": None,
                "avg_win": None, "avg_loss": None, "avg_win_loss_ratio": None,
                "profit_factor": None, "expectancy_per_trade": None,
                "breakeven_win_rate_pct": None, "total_pnl": 0.0,
            }

        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        win_rate_frac = len(wins) / total_closed
        avg_win = (sum(wins) / len(wins)) if wins else 0.0
        avg_loss = (sum(losses) / len(losses)) if losses else 0.0  # <= 0 oder 0.0

        avg_win_loss_ratio = (avg_win / abs(avg_loss)) if avg_loss != 0 else None
        gross_win = sum(wins)
        gross_loss = abs(sum(losses))
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else None

        expectancy_per_trade = win_rate_frac * avg_win + (1 - win_rate_frac) * avg_loss

        # Benoetigte Trefferquote zum Breakeven bei gegebenem Chance/Risiko-Verhaeltnis
        # (Standardformel: breakeven_win_rate = risk / (risk + reward) = 1 / (1 + R:R)).
        breakeven_win_rate_pct = (100.0 / (1 + avg_win_loss_ratio)) if avg_win_loss_ratio else None

        return {
            "total_closed_trades": total_closed,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": win_rate_frac * 100,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "avg_win_loss_ratio": avg_win_loss_ratio,
            "profit_factor": profit_factor,
            "expectancy_per_trade": expectancy_per_trade,
            "breakeven_win_rate_pct": breakeven_win_rate_pct,
            "total_pnl": sum(pnls),
        }

    def get_today_realized_pnl(self) -> float:
        today = datetime.now(timezone.utc).date().isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT SUM(pnl_abs) as total FROM trades WHERE status='closed' AND exit_time LIKE ?",
                (f"{today}%",),
            ).fetchone()
            return float(row["total"]) if row and row["total"] is not None else 0.0

    def export_csv(self) -> str:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM trades ORDER BY id DESC").fetchall()
        buf = io.StringIO()
        if rows:
            writer = csv.DictWriter(buf, fieldnames=rows[0].keys())
            writer.writeheader()
            for r in rows:
                writer.writerow(dict(r))
        return buf.getvalue()

    def to_dict_list(self, rows: list[sqlite3.Row]) -> list[dict]:
        return [dict(r) for r in rows]
