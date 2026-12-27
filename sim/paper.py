"""Papier-Simulation: 5 Aktien-Taktiken und die ETF-Taktiken (sim/etf_papier.py, z. B. H1 „Nasdaq in Dritteln“)
handeln parallel mit virtuellem Geld (je 1.000 EUR).

  python -m sim.paper loop     Dauerlauf (Server-Dienst `tradebot-sim`)
  python -m sim.paper report   Markdown-Bericht aller Taktiken (auch nach sim/data/bericht.md)
  python -m sim.paper status   eine Zeile je Taktik

Kein Broker, keine API-Schluessel, kein Zugriff auf app/trading212_client.py oder .env.
Kurse nur von Yahoo (yfinance), gebuendelt und gedrosselt.

Tages-Taktiken: Nach Tagesschluss (+20 Min.) wird die fertige Tageskerze abgerechnet, genau wie im Backtest
(Fuellung zum Eroeffnungskurs bzw. am Trigger, Stops gegen Tief/Hoch). Untertags wird nur der Kurswert der
offenen Position aktualisiert. Intraday (ORB): jede abgeschlossene 5-Minuten-Kerze, Fuellung an der naechsten.

Dateien je Taktik in sim/data/<taktik>/: konto.json (Konto, Position, Auftraege), trades.csv, equity.csv.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
import traceback
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from sim import marketdata as md
from sim.engine import Account, DailyEngine, START_CAPITAL
from sim.etf_papier import EtfPapier, bericht_zeilen
from sim.intraday import IntradayEngine, OrbRvol
from sim.metrics import fmt, summarize
from sim.tactics import DAILY_TACTICS

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
LOG = DATA / "sim.log"
TRADE_FIELDS = ["sym", "entry_time", "exit_time", "entry", "exit", "qty", "init_stop", "pnl_eur", "r", "fees_eur",
                "slippage_eur", "bars", "why", "note"]
HEARTBEAT_S = 300
INTRADAY_FETCH_S = 60
DAILY_HISTORY = "2y"


def log(msg: str) -> None:
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC {msg}"
    print(line, flush=True)
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 5_000_000:
            LOG.replace(LOG.with_suffix(".log.1"))
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


class Slot:
    """Eine Taktik mit eigenem Konto und eigenen Dateien."""

    def __init__(self, key: str, title: str, kind: str):
        self.key, self.title, self.kind = key, title, kind
        self.dir = DATA / key
        self.acc = Account()
        self.meta: dict = {}

    @property
    def path(self) -> Path:
        return self.dir / "konto.json"

    def load(self) -> dict:
        if not self.path.exists():
            return {}
        d = json.loads(self.path.read_text(encoding="utf-8"))
        self.acc = Account.from_dict(d["account"], d.get("trades", []))
        self.meta = d.get("meta", {})
        return d

    def save(self, engine_state: dict) -> None:
        eq = self.acc.value()
        p = self.acc.pos
        _write_json(self.path, dict(
            taktik=self.key, titel=self.title, art=self.kind, aktualisiert=datetime.now(timezone.utc).isoformat(),
            konto_eur=round(eq, 2), bargeld_eur=round(self.acc.cash, 2),
            offene_position=None if p is None else dict(titel=p.sym, seit=p.entry_date, einstieg=p.entry,
                                                       stueck=p.qty, stop=round(p.stop, 4), ziel=p.tp,
                                                       kurs=p.last, risiko_eur=round(p.risk_eur, 2)),
            account=self.acc.to_dict(), trades=self.acc.trades, engine=engine_state, meta=self.meta))
        with (self.dir / "trades.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=TRADE_FIELDS, extrasaction="ignore")
            w.writeheader()
            for t in self.acc.trades:
                w.writerow(t)

    def equity_row(self, ts: str) -> None:
        f = self.dir / "equity.csv"
        new = not f.exists()
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self.acc.pos
        with f.open("a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["zeit", "konto_eur", "bargeld_eur", "position"])
            w.writerow([ts, round(self.acc.value(), 4), round(self.acc.cash, 4), p.sym if p else ""])


class Simulation:
    def __init__(self):
        self.uni = md.us_universe()
        self.daily = []      # (slot, tactic, engine)
        for T in DAILY_TACTICS:
            tac = T()
            slot = Slot(tac.key, tac.title, "daily")
            d = slot.load()
            eng = DailyEngine(tac, slot.acc)
            eng.load(d.get("engine", {}))
            self.daily.append((slot, tac, eng))
        self.orb_slot = Slot(OrbRvol.key, OrbRvol.title, "intraday")
        d = self.orb_slot.load()
        self.orb = IntradayEngine(self.orb_slot.acc)
        self.orb.load(d.get("engine", {}))
        if not d:
            self.orb_slot.meta["started"] = str(md.now_et().date())
            self.orb_slot.equity_row(md.now_et().isoformat(timespec="minutes"))
            self.orb_slot.save(self.orb.to_dict())
        self.etf = EtfPapier(ordner=DATA, log=log)      # ETF-Taktiken mit Zielgewicht
        self.next_try = {"daily": 0.0, "intraday": 0.0, "hist": 0.0}
        self.backoff = {"daily": 60.0, "intraday": 60.0, "hist": 60.0}
        self.last_mark = 0.0
        self.last_prices: dict[str, float] = {}
        self.status = "Start"

    # -- Rueckoff --------------------------------------------------------
    def _due(self, k: str) -> bool:
        return time.time() >= self.next_try[k]

    def _ok(self, k: str, wait: float) -> None:
        self.backoff[k] = 60.0
        self.next_try[k] = time.time() + wait

    def _fail(self, k: str, e: Exception) -> None:
        log(f"FEHLER Abruf {k}: {type(e).__name__}: {e} | neuer Versuch in {self.backoff[k]:.0f} s")
        self.next_try[k] = time.time() + self.backoff[k]
        self.backoff[k] = min(self.backoff[k] * 2, 900.0)

    # -- Tages-Taktiken ----------------------------------------------------
    def run_daily(self, now_utc: datetime) -> None:
        fd = md.last_final_day(now_utc)
        todo = [x for x in self.daily if x[0].meta.get("last_day", "") < str(fd)]
        if not todo or not self._due("daily"):
            return
        try:
            data = md.download(self.uni + [md.INDEX_SYMBOL], "1d", period=DAILY_HISTORY)
        except Exception as e:
            self._fail("daily", e)
            return
        data = md.drop_unfinished_daily(data, fd)
        idx = data.pop(md.INDEX_SYMBOL, None)
        if idx is None or pd.Timestamp(fd) not in idx.index:
            self._fail("daily", RuntimeError(f"Tageskerze {fd} noch nicht bei Yahoo"))
            return
        self._ok("daily", 0)
        for slot, tac, eng in todo:
            try:
                ind = tac.prepare(data, idx)
                last = slot.meta.get("last_day", "")
                if not last:
                    # Neustart der Taktik: keine Vergangenheit nachspielen, nur Auftraege fuer den naechsten Tag
                    eng.pending = tac.signals(pd.Timestamp(fd), ind, eng)
                    slot.meta["started"] = str(fd)
                    slot.equity_row(str(fd) + "T16:00:00-05:00")
                    log(f"{slot.key}: gestartet mit {START_CAPITAL:.0f} EUR, {len(eng.pending)} Auftrag/Auftraege "
                        f"fuer den naechsten Handelstag")
                else:
                    days = [d for d in idx.index if str(d.date()) > last and d <= pd.Timestamp(fd)]
                    for d in days:
                        n_tr = len(slot.acc.trades)
                        had = slot.acc.pos.sym if slot.acc.pos else ""
                        eng.process_day(d, ind)
                        for t in slot.acc.trades[n_tr:]:
                            log(f"{slot.key}: VERKAUF {t['sym']} {t['exit']} ({t['why']}), {t['pnl_eur']:+.2f} EUR, "
                                f"{t['r']:+.2f} R")
                        p = slot.acc.pos
                        if p and p.sym != had:
                            log(f"{slot.key}: KAUF {p.sym} {p.qty} Stk. zu {p.entry:.2f}, Stop {p.stop:.2f}")
                    for ts, v in slot.acc.equity:
                        slot.equity_row(ts + "T16:00:00-05:00")
                    slot.acc.equity = []
                    log(f"{slot.key}: Tag(e) {', '.join(str(d.date()) for d in days) or '-'} abgerechnet, "
                        f"Konto {slot.acc.value():.2f} EUR, {len(eng.pending)} Auftrag/Auftraege fuer morgen")
                slot.meta["last_day"] = str(fd)
                reg = getattr(tac, "regime", None)
                slot.meta["marktfilter"] = "kein" if reg is None else ("an" if bool(reg.get(pd.Timestamp(fd), False))
                                                                     else "aus (S&P 500 unter dem Trend, keine Einstiege)")
                slot.meta["pending"] = [f"{o.sym} ({o.kind}{'' if o.trigger is None else ' ' + format(o.trigger, '.2f')})"
                                        for o in eng.pending]
                slot.save(eng.to_dict())
            except Exception:
                log(f"FEHLER {slot.key}:\n{traceback.format_exc()}")

    # -- Intraday ----------------------------------------------------------
    def run_intraday(self, now_utc: datetime) -> None:
        state = md.market_state(now_utc)
        today = md.now_et(now_utc).date()
        if state == "open":
            if self.orb.day != str(today):
                if not self._due("hist"):
                    return
                try:
                    hist = md.download(self.uni, "5m", period="15d")
                except Exception as e:
                    self._fail("hist", e)
                    return
                self._ok("hist", 0)
                self.orb.start_day(today, hist)
                self.orb_slot.meta["ended"] = ""
                log(f"{OrbRvol.key}: Handelstag {today} gestartet, Volumen-Basis fuer {len(self.orb.base)} Titel")
                self.orb_slot.save(self.orb.to_dict())
            if not self._due("intraday"):
                return
            try:
                bars = md.download(self.uni, "5m", period="1d")
            except Exception as e:
                self._fail("intraday", e)
                return
            self._ok("intraday", INTRADAY_FETCH_S)
            todays = {s: md.completed_intraday(g[g.index.date == today], now_utc) for s, g in bars.items()}
            todays = {s: g for s, g in todays.items() if not g.empty}
            for s, g in todays.items():
                self.last_prices[s] = float(g["close"].iloc[-1])
            n_tr, had = len(self.orb_slot.acc.trades), self.orb_slot.acc.pos
            n = self.orb.on_bars(todays)
            for t in self.orb_slot.acc.trades[n_tr:]:
                log(f"{OrbRvol.key}: VERKAUF {t['sym']} {t['exit']} ({t['why']}), {t['pnl_eur']:+.2f} EUR, {t['r']:+.2f} R")
            p = self.orb_slot.acc.pos
            if p and p is not had:
                log(f"{OrbRvol.key}: KAUF {p.sym} {p.qty} Stk. zu {p.entry:.2f}, Stop {p.stop:.2f}, Ziel {p.tp:.2f}")
            if n:
                self.orb_slot.save(self.orb.to_dict())
            self.mark(now_utc)
        elif self.orb.day == str(today) and not self.orb_slot.meta.get("ended"):
            self.orb.end_day(self.last_prices)
            self.orb_slot.meta["ended"] = "1"
            self.orb_slot.equity_row(md.now_et(now_utc).isoformat(timespec="minutes"))
            self.orb_slot.save(self.orb.to_dict())
            log(f"{OrbRvol.key}: Handelstag {today} beendet, Konto {self.orb_slot.acc.value():.2f} EUR, "
                f"{len(self.orb_slot.acc.trades)} Trades seit Start")

    def mark(self, now_utc: datetime) -> None:
        """Alle 5 Minuten: Kurswert offener Positionen und Equity-Zeile je Taktik."""
        if time.time() - self.last_mark < 290:
            return
        self.last_mark = time.time()
        ts = md.now_et(now_utc).isoformat(timespec="minutes")
        for slot, _, eng in self.daily:
            p = slot.acc.pos
            if p and p.sym in self.last_prices:
                p.last = self.last_prices[p.sym]
            slot.equity_row(ts)
        self.orb_slot.equity_row(ts)

    # -- Takt ----------------------------------------------------------------
    def tick(self, now_utc: datetime | None = None) -> None:
        now_utc = now_utc or datetime.now(timezone.utc)
        self.run_daily(now_utc)
        try:                                            # darf die Aktien-Taktiken nie aufhalten
            self.etf.lauf(now_utc)
        except Exception:
            log(f"FEHLER ETF-Taktiken:\n{traceback.format_exc()}")
        self.run_intraday(now_utc)
        self.status = md.market_state(now_utc)

    def heartbeat(self) -> str:
        parts = []
        for slot, _, eng in self.daily:
            p = slot.acc.pos
            parts.append(f"{slot.key} {slot.acc.value():.2f}" + (f" [{p.sym}]" if p else "") +
                         (f" ({len(eng.pending)} Auftr.)" if eng.pending else ""))
        p = self.orb_slot.acc.pos
        parts.append(f"{OrbRvol.key} {self.orb_slot.acc.value():.2f}" + (f" [{p.sym}]" if p else ""))
        parts += self.etf.lebenszeichen()
        line = f"sim lebt | US-Markt {self.status} | " + " | ".join(parts)
        try:
            (DATA / "heartbeat.txt").write_text(f"{datetime.now(timezone.utc):%F %T} UTC {line}\n", encoding="utf-8")
        except Exception:
            pass
        return line


def loop() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    log("Papier-Simulation startet (nur virtuelles Geld, kein Broker)")
    sim = None
    last_hb = 0.0
    while True:
        try:
            if sim is None:
                sim = Simulation()
                log(f"{len(sim.uni)} US-Titel, Taktiken: " + ", ".join(
                    [s.key for s, _, _ in sim.daily] + [OrbRvol.key] + [k.t.key for k in sim.etf.konten]))
            sim.tick()
            if time.time() - last_hb >= HEARTBEAT_S:
                last_hb = time.time()
                log(sim.heartbeat())
        except KeyboardInterrupt:
            log("beendet (Strg+C)")
            return
        except BaseException:
            log(f"FEHLER im Takt:\n{traceback.format_exc()}")
            time.sleep(30)
        time.sleep(15)


# ---------------------------------------------------------------------------
def _read_equity(p: Path) -> list[tuple[str, float]]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as f:
        return [(r["zeit"], float(r["konto_eur"])) for r in csv.DictReader(f)]


def report(write: bool = True) -> str:
    bt = {}
    bfile = HERE / "backtest_results.json"
    if bfile.exists():
        bt = json.loads(bfile.read_text(encoding="utf-8"))
    keys = [T.key for T in DAILY_TACTICS] + [OrbRvol.key]
    L = [f"# Papier-Simulation: Bericht ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)", "",
         "Virtuelles Geld, je Taktik 1.000 € Start, 0,75 % Risiko, höchstens 1 Position. Kosten: FX 0,15 % + "
         "Slippage 0,10 % je Richtung. Kein echter Handel.", "",
         "## Papierhandel seit Start", "",
         "| Taktik | Start | Konto | Trades | G/V € | Summe R | Ø R | Treffer | Max-DD | Offene Position | Aufträge | Marktfilter |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    details = []
    for k in keys:
        f = DATA / k / "konto.json"
        if not f.exists():
            L.append(f"| {k} | noch nicht gestartet | | | | | | | | | | |")
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        acc = Account.from_dict(d["account"], d.get("trades", []))
        eq = _read_equity(DATA / k / "equity.csv")
        s = summarize(acc.trades, eq or [(d.get("aktualisiert", "")[:10], acc.value())], START_CAPITAL)
        p = d.get("offene_position")
        pos = "–" if not p else f"{p['titel']} seit {str(p['seit'])[:16]}, Einstieg {p['einstieg']:.2f}, Stop {p['stop']:.2f}"
        pend = ", ".join(d.get("meta", {}).get("pending", [])) if d.get("art") == "daily" else "–"
        L.append(f"| {d['titel']} | {d.get('meta', {}).get('started', str(d.get('engine', {}).get('day', ''))) or '–'} | "
                 f"{fmt(acc.value())} € | {s['trades']} | {fmt(s.get('pnl_eur'))} | {fmt(s.get('sum_r'))} | "
                 f"{fmt(s.get('avg_r'))} | {fmt(s.get('winrate_pct'), 0, ' %')} | {fmt(s.get('max_dd_pct'), 1, ' %')} | "
                 f"{pos} | {pend or '–'} | {d.get('meta', {}).get('marktfilter', '–')} |")
        if acc.trades:
            details.append(f"### {d['titel']}")
            details.append("| Titel | Einstieg | Ausstieg | Kauf | Verkauf | G/V € | R | Grund |")
            details.append("|---|---|---|---|---|---|---|---|")
            for t in acc.trades[-20:]:
                details.append(f"| {t['sym']} | {str(t['entry_time'])[:16]} | {str(t['exit_time'])[:16]} | "
                               f"{fmt(float(t['entry']))} | {fmt(float(t['exit']))} | {fmt(float(t['pnl_eur']))} | "
                               f"{fmt(float(t['r']))} | {t['why']} |")
            details.append("")
    L += [""] + bericht_zeilen(DATA)
    if bt:
        from sim.backtest import render_md
        L += ["", "## Historischer Backtest (zum Vergleich)", ""] + render_md(bt).splitlines()[2:]
    else:
        L += ["", "Historischer Backtest: noch keine `sim/backtest_results.json` (python -m sim.backtest)."]
    if details:
        L += ["", "## Trades (je Taktik die letzten 20)", ""] + details
    txt = "\n".join(L) + "\n"
    if write:
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / "bericht.md").write_text(txt, encoding="utf-8")
        except Exception:
            pass
    return txt


def main(argv: list[str]) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else "loop"
    if cmd == "loop":
        loop()
    elif cmd == "report":
        print(report())
    elif cmd == "status":
        print(Simulation().heartbeat())
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
