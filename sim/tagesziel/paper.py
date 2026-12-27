"""Papier-Dauerlauf des Tagesziel-Bots: beide Taktiken handeln parallel mit virtuellem Geld (je 1.000 EUR).

Getrennt vom bestehenden sim.paper (eigener Prozess, eigene Dateien, eigenes Log):
  data/tagesziel/<taktik>/konto.json   Konto, Position, Zustand der Tagessteuerung
  data/tagesziel/<taktik>/trades.csv   alle Trades
  data/tagesziel/<taktik>/tage.csv     eine Zeile je Handelstag (Ziel erreicht? Tagesergebnis, Grund)
  data/tagesziel/<taktik>/equity.csv   Kontowert alle 5 Minuten waehrend der Handelszeit
  data/tagesziel/lauf.log, heartbeat.txt, pid.txt, bericht.md
Stoppen: `python -m sim.tagesziel stop` (legt data/tagesziel/STOP an, der Lauf endet beim naechsten Takt).

Kein Broker, keine API-Schluessel, kein Zugriff auf app/ oder .env. Kurse nur von Yahoo (yfinance), alle 60 s
ein gebuendelter Abruf der 5-Minuten-Kerzen. Startet der Lauf mitten im Handelstag, werden die schon
vergangenen Kerzen dieses Tages NICHT nachgespielt: gehandelt wird nur ab dem Start.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from sim import marketdata as md
from sim.engine import START_CAPITAL
from sim.metrics import fmt
from sim.tagesziel.kern import Konto, TageszielEngine
from sim.tagesziel.taktiken import TAKTIKEN

DATA = md.ROOT / "data" / "tagesziel"
LOG = DATA / "lauf.log"
STOP = DATA / "STOP"
FETCH_S = 60
HEARTBEAT_S = 300
TRADE_FIELDS = ["sym", "richtung", "phase", "entry_time", "exit_time", "entry", "exit", "qty", "init_stop", "pnl_eur",
                "brutto_eur", "kosten_eur", "r", "bars", "why", "note"]
TAG_FIELDS = ["tag", "start_eur", "ende_eur", "tag_pct", "ziel_erreicht", "trades", "phase", "grund", "tief_pct",
              "hoch_pct"]


def log(msg: str) -> None:
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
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


def _append_csv(p: Path, fields: list[str], row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


class Slot:
    """Eine Taktik mit eigenem Konto, eigener Tagessteuerung und eigenen Dateien."""

    def __init__(self, T):
        self.tac = T()
        self.key, self.title = T.key, T.title
        self.dir = DATA / self.key
        d = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.acc = Konto.from_dict(d["account"], d.get("trades", [])) if d else Konto(START_CAPITAL)
        self.eng = TageszielEngine(self.tac, self.acc)
        self.eng.load(d.get("engine", {}))
        self.meta = d.get("meta", {"started": str(md.now_et().date())})

    @property
    def path(self) -> Path:
        return self.dir / "konto.json"

    def save(self) -> None:
        p = self.acc.pos
        _write_json(self.path, dict(
            taktik=self.key, titel=self.title, aktualisiert=datetime.now(timezone.utc).isoformat(),
            konto_eur=round(self.acc.value(), 2), tag=self.eng.day, phase=self.eng.phase, grund=self.eng.grund,
            tag_pct=round(self.eng.tag_pct(), 4), ziel_erreicht=self.eng.ziel_erreicht,
            offene_position=None if p is None else dict(titel=p.sym, richtung="long" if p.side > 0 else "short",
                                                       seit=p.entry_time, einstieg=p.entry, stueck=p.qty,
                                                       stop=round(p.stop, 4), ziel=p.tp, kurs=p.last),
            account=self.acc.to_dict(), trades=self.acc.trades, engine=self.eng.to_dict(), meta=self.meta))
        with (self.dir / "trades.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=TRADE_FIELDS, extrasaction="ignore")
            w.writeheader()
            for t in self.acc.trades:
                w.writerow(t)

    def equity_row(self, ts: str) -> None:
        p = self.acc.pos
        _append_csv(self.dir / "equity.csv", ["zeit", "konto_eur", "tag_pct", "phase", "position"],
                    dict(zeit=ts, konto_eur=round(self.acc.value(), 4), tag_pct=round(self.eng.tag_pct(), 4),
                         phase=self.eng.phase, position="" if p is None else f"{p.sym} {'long' if p.side > 0 else 'short'}"))

    def close_day(self, last_px: dict[str, float]) -> None:
        if not self.eng.day or self.meta.get("ended") == self.eng.day:
            return
        n = len(self.acc.trades)
        self.eng.end_day(last_px)
        for t in self.acc.trades[n:]:
            log(f"{self.key}: SCHLUSS {t['sym']} {t['richtung']} {t['exit']} ({t['why']}), {t['pnl_eur']:+.2f} EUR")
        r = self.eng.ergebnis()
        _append_csv(self.dir / "tage.csv", TAG_FIELDS, r)
        self.meta["ended"] = self.eng.day
        log(f"{self.key}: Tag {r['tag']} beendet: {r['tag_pct']:+.3f} %, Ziel {'erreicht' if r['ziel_erreicht'] else 'nicht erreicht'}, "
            f"{r['trades']} Trades, Konto {self.acc.value():.2f} EUR ({r['grund']})")
        self.save()


class Lauf:
    def __init__(self):
        self.uni = md.us_universe()
        self.slots = [Slot(T) for T in TAKTIKEN]
        self.next_fetch = 0.0
        self.backoff = 60.0
        self.last_mark = 0.0
        self.last_px: dict[str, float] = {}
        self.status = "Start"

    def _fail(self, what: str, e: Exception) -> None:
        log(f"FEHLER Abruf {what}: {type(e).__name__}: {e} | neuer Versuch in {self.backoff:.0f} s")
        self.next_fetch = time.time() + self.backoff
        self.backoff = min(self.backoff * 2, 900.0)

    def tick(self, now_utc: datetime | None = None) -> None:
        now_utc = now_utc or datetime.now(timezone.utc)
        state = md.market_state(now_utc)
        self.status = state
        today = str(md.now_et(now_utc).date())
        if state != "open":
            for s in self.slots:
                if s.eng.day:
                    s.close_day(self.last_px)
            return
        if time.time() < self.next_fetch:
            return
        new_day = [s for s in self.slots if s.eng.day != today]
        try:
            hist = md.download(self.uni, "5m", period="15d") if new_day else None
            bars = md.download(self.uni, "5m", period="1d")
        except Exception as e:
            self._fail("5m", e)
            return
        self.backoff = 60.0
        self.next_fetch = time.time() + FETCH_S
        todays = {s: md.completed_intraday(g[g.index.date == md.now_et(now_utc).date()], now_utc) for s, g in bars.items()}
        todays = {s: g for s, g in todays.items() if not g.empty}
        for s, g in todays.items():
            self.last_px[s] = float(g["close"].iloc[-1])
        last_ts = max((g.index[-1] for g in todays.values()), default=None)
        for s in new_day:
            s.close_day(self.last_px)              # alter Tag nicht sauber beendet (z. B. PC war aus)
            s.eng.start_day(md.now_et(now_utc).date(), hist)
            s.meta["ended"] = ""
            o, _ = md.session_times(md.now_et(now_utc).date())
            if last_ts is not None and last_ts.to_pydatetime() > o:
                s.eng.last_ts = last_ts.isoformat()   # Start mitten im Tag: Vergangenes nicht nachspielen
                log(f"{s.key}: Start mitten im Tag, gehandelt wird ab der Kerze nach {last_ts:%H:%M} ET")
            log(f"{s.key}: Handelstag {today} gestartet, Konto {s.acc.value():.2f} EUR, Phase {s.eng.phase}")
            s.save()
        for s in self.slots:
            n_tr, had, ph = len(s.acc.trades), s.acc.pos, s.eng.phase
            n = s.eng.on_bars(todays)
            for t in s.acc.trades[n_tr:]:
                log(f"{s.key}: SCHLUSS {t['sym']} {t['richtung']} {t['exit']} ({t['why']}), {t['pnl_eur']:+.2f} EUR, "
                    f"{t['r']:+.2f} R, Phase {t['phase']}")
            p = s.acc.pos
            if p is not None and p is not had:
                log(f"{s.key}: EROEFFNET {p.sym} {'long' if p.side > 0 else 'short'} {p.qty} Stk. zu {p.entry:.2f}, "
                    f"Stop {p.stop:.2f}, Ziel {p.tp if p.tp is None else round(p.tp, 2)}, Phase {p.phase}")
            if s.eng.phase != ph:
                log(f"{s.key}: Phase {ph} -> {s.eng.phase} (Tag {s.eng.tag_pct():+.3f} %) {s.eng.grund}")
            if n:
                s.save()
        if time.time() - self.last_mark >= 290:
            self.last_mark = time.time()
            ts = md.now_et(now_utc).isoformat(timespec="minutes")
            for s in self.slots:
                s.equity_row(ts)

    def heartbeat(self) -> str:
        parts = []
        for s in self.slots:
            p = s.acc.pos
            parts.append(f"{s.key} {s.acc.value():.2f} EUR, Tag {s.eng.tag_pct():+.3f} %, {s.eng.phase}"
                         + (f" [{p.sym} {'long' if p.side > 0 else 'short'}]" if p else ""))
        line = f"tagesziel lebt | US-Markt {self.status} | " + " | ".join(parts)
        try:
            (DATA / "heartbeat.txt").write_text(f"{datetime.now(timezone.utc):%F %T} UTC {line}\n", encoding="utf-8")
        except Exception:
            pass
        return line


def loop(einmal: bool = False) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    if not einmal:
        if STOP.exists():
            STOP.unlink()
        (DATA / "pid.txt").write_text(str(os.getpid()), encoding="utf-8")
    log(f"Tagesziel-Papierlauf startet (PID {os.getpid()}, nur virtuelles Geld, kein Broker)"
        + (" - Probelauf, ein Takt" if einmal else ""))
    lauf, last_hb = None, 0.0
    while True:
        try:
            if STOP.exists():
                log("beendet (STOP-Datei)")
                STOP.unlink()
                break
            if lauf is None:
                lauf = Lauf()
                log(f"{len(lauf.uni)} US-Titel, Taktiken: " + ", ".join(s.key for s in lauf.slots))
            lauf.tick()
            if einmal or time.time() - last_hb >= HEARTBEAT_S:
                last_hb = time.time()
                log(lauf.heartbeat())
            if einmal:
                break
        except KeyboardInterrupt:
            log("beendet (Strg+C)")
            break
        except BaseException:
            log(f"FEHLER im Takt:\n{traceback.format_exc()}")
            if einmal:
                break
            time.sleep(30)
        time.sleep(15)
    if not einmal:
        try:
            (DATA / "pid.txt").unlink()
        except Exception:
            pass


def report(write: bool = True) -> str:
    L = [f"# Tagesziel-Bot: Papierlauf ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)", "",
         "Virtuelles Geld, je Taktik 1.000 €. Tagesziel +0,1 % nach Kosten, danach nur sichere Trades. Kein echter Handel.",
         "", "| Taktik | Start | Konto | Heute | Phase | Tage | Ziel erreicht | Tage im Minus | Trades | G/V € | Kosten € |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for T in TAKTIKEN:
        f = DATA / T.key / "konto.json"
        if not f.exists():
            L.append(f"| {T.title} | noch nicht gestartet | | | | | | | | | |")
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        tage = []
        tf = DATA / T.key / "tage.csv"
        if tf.exists():
            with tf.open(encoding="utf-8") as fh:
                tage = list(csv.DictReader(fh))
        tr = d.get("trades", [])
        L.append(f"| {T.title} | {d.get('meta', {}).get('started', '–')} | {fmt(float(d['konto_eur']))} € | "
                 f"{fmt(float(d.get('tag_pct', 0)), 3, ' %')} | {d.get('phase')} | {len(tage)} | "
                 f"{sum(1 for t in tage if t['ziel_erreicht'] == 'True')} | {sum(1 for t in tage if float(t['tag_pct']) < 0)} | "
                 f"{len(tr)} | {fmt(sum(float(t['pnl_eur']) for t in tr))} | {fmt(sum(float(t['kosten_eur']) for t in tr))} |")
    txt = "\n".join(L) + "\n"
    if write:
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "bericht.md").write_text(txt, encoding="utf-8")
    return txt


def main(argv: list[str]) -> None:
    cmd = argv[1]
    if cmd == "loop":
        loop()
    elif cmd == "probe":
        loop(einmal=True)
    elif cmd == "status":
        print(Lauf().heartbeat())
    elif cmd == "report":
        print(report())
    elif cmd == "stop":
        DATA.mkdir(parents=True, exist_ok=True)
        STOP.write_text("stop", encoding="utf-8")
        print("STOP-Datei angelegt. Der Lauf endet innerhalb von rund 15 Sekunden (siehe data/tagesziel/lauf.log).")
