"""Nr. 2: Intraday-Taktik ORB-RVOL (Opening-Range-Breakout mit relativem Volumen), 5-Minuten-Kerzen.

Regeln (Zeiten ET, Kerzen-Startzeit):
- Range 9:30-9:55 (6 Kerzen): ORH/ORL. Breite 0,6-2,5 % von ORH.
- Filter: relatives Volumen der 6 Range-Kerzen >= 1,3x Mittel der letzten 10 Tage (mind. 5 Tage Historie),
  Gap zur Vortages-Schlusskerze >= 0 %.
- Signal: Kerze mit Start 10:00-11:25 schliesst ueber ORH, Kerzenvolumen >= 1,5x Mittel derselben Uhrzeit
  der letzten 10 Tage, Schluss ueber dem Tages-VWAP. Bei mehreren: hoechstes RVOL * Gap.
- Einstieg: Eroeffnung der naechsten Kerze. Stop ORL, Trade entfaellt bei Stop-Abstand > 1,5 %.
- Ziel 2,5R (Limit), bei +1R Stop auf Einstieg (ab naechster Kerze). Ausstieg spaetestens zur Eroeffnung
  der Kerze 15 Minuten vor Schluss. Nie ueber Nacht. Neuer Einstieg nach Ausstieg erlaubt (bis 11:25).
- Stop und Ziel in derselben Kerze -> Stop (pessimistisch).
Gegenueber dem Vorschlag gelockert (damit am ersten Tag Trades entstehen): RVOL 1,3 statt 1,5, Gap >= 0 % statt 0,5 %.
Variante 2 (2026-12-14): Ausbruchsvolumen gegen dieselbe Uhrzeit der Vortage statt gegen die Range-Kerzen
(Variante 1: nur 2 Trades in 60 Tagen, weil die Eroeffnungskerzen immer das hoechste Volumen haben).
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta

import pandas as pd

from sim.engine import Account
from sim.marketdata import ET, session_times

OR_BARS = 6
RVOL_MIN = 1.3
GAP_MIN = 0.0
WIDTH_MIN, WIDTH_MAX = 0.006, 0.025
BAR_VOL_MULT = 1.5
MAX_STOP = 0.015
TARGET_R = 2.5
BE_R = 1.0
ENTRY_FROM, ENTRY_TO = dtime(10, 0), dtime(11, 25)


def _day_of(df: pd.DataFrame, d: date) -> pd.DataFrame:
    return df[df.index.date == d]


class OrbRvol:
    key = "orb_rvol"
    kind = "intraday"
    title = "ORB-RVOL (Intraday 5 Min.)"


class IntradayEngine:
    """Verarbeitet 5-Minuten-Kerzen eines Tages nacheinander. Gleicher Code fuer Backtest und Papierhandel."""

    def __init__(self, account: Account):
        self.acc = account
        self.t = OrbRvol()
        self.day: str = ""
        self.base: dict[str, dict] = {}     # sym -> {or_vol_mean, prev_close}
        self.orc: dict[str, dict] | None = None  # Opening Range je Titel (None = noch nicht berechnet)
        self.last_ts: str = ""
        self.pending: str = ""
        self.flat_at: str = ""

    # -- Tagesbeginn -------------------------------------------------------
    def start_day(self, d: date, hist: dict[str, pd.DataFrame]) -> None:
        """hist: 5m-Kerzen der Vortage (ET). Rechnet die Volumen-Basis und den Vortagesschluss."""
        self.end_day()
        self.day = str(d)
        self.base = {}
        for s, g in hist.items():
            g = g[g.index.date < d]
            if g.empty:
                continue
            days = sorted(set(g.index.date))[-10:]
            vols = []
            for dd in days:
                x = _day_of(g, dd)
                x = x[x.index.time < dtime(10, 0)]
                if len(x) >= OR_BARS:
                    vols.append(float(x["volume"].iloc[:OR_BARS].sum()))
            last_day = _day_of(g, days[-1])
            if len(vols) >= 5 and not last_day.empty:
                h = g[pd.Index(g.index.date).isin(days)]
                slot = h.groupby(h.index.strftime("%H:%M"))["volume"].mean()
                self.base[s] = dict(or_vol_mean=sum(vols) / len(vols), prev_close=float(last_day["close"].iloc[-1]),
                                    slot_vol={k: float(v) for k, v in slot.items()})
        self.orc = None
        self.last_ts = ""
        self.pending = ""
        _, close = session_times(d)
        self.flat_at = (close - timedelta(minutes=15)).isoformat()

    def end_day(self, last_px: dict[str, float] | None = None) -> None:
        """Sicherheitsnetz: offene Intraday-Position zum letzten Kurs schliessen (nie ueber Nacht)."""
        p = self.acc.pos
        if p is not None:
            px = (last_px or {}).get(p.sym, p.last)
            self.acc.sell(self.last_ts or self.day, px, "Tagesende (Sicherheitsnetz)", "market")
        self.pending = ""

    # -- Opening Range -------------------------------------------------------
    def _compute_or(self, today: dict[str, pd.DataFrame]) -> None:
        self.orc = {}
        for s, g in today.items():
            b = self.base.get(s)
            x = g[g.index.time < dtime(10, 0)]
            if b is None or len(x) < OR_BARS or b["or_vol_mean"] <= 0:
                continue
            x = x.iloc[:OR_BARS]
            orh, orl = float(x["high"].max()), float(x["low"].min())
            width = (orh - orl) / orh
            rvol = float(x["volume"].sum()) / b["or_vol_mean"]
            gap = float(x["open"].iloc[0]) / b["prev_close"] - 1
            ok = WIDTH_MIN <= width <= WIDTH_MAX and rvol >= RVOL_MIN and gap >= GAP_MIN
            self.orc[s] = dict(orh=orh, orl=orl, width=width, rvol=rvol, gap=gap, ok=ok,
                               bar_vol=float(x["volume"].sum()) / OR_BARS)

    # -- Kerzen verarbeiten -----------------------------------------------
    def on_bars(self, today: dict[str, pd.DataFrame]) -> int:
        """today: abgeschlossene 5m-Kerzen des laufenden Tages je Titel. Verarbeitet nur neue Zeitstempel."""
        stamps = sorted(set().union(*[set(g.index) for g in today.values()])) if today else []
        n = 0
        for ts in stamps:
            iso = ts.isoformat()
            if self.last_ts and iso <= self.last_ts:
                continue
            self._step(ts, today)
            self.last_ts = iso
            n += 1
        return n

    def _bar(self, today, sym, ts):
        g = today.get(sym)
        if g is None or ts not in g.index:
            return None
        return g.loc[ts]

    def _step(self, ts: pd.Timestamp, today: dict[str, pd.DataFrame]) -> None:
        iso = ts.isoformat()
        flat = iso >= self.flat_at
        # 1) Auftrag von der letzten Kerze fuellen
        if self.pending and self.acc.pos is None:
            sym, self.pending = self.pending, ""
            bar = self._bar(today, sym, ts)
            if bar is not None and not flat:
                entry, stop = float(bar["open"]), self.orc[sym]["orl"]
                if stop < entry and (entry - stop) / entry <= MAX_STOP:
                    tp = entry + TARGET_R * (entry - stop)
                    p = self.acc.buy(sym, iso, entry, stop, tp=tp, note=f"RVOL {self.orc[sym]['rvol']:.1f}, "
                                                                     f"Gap {self.orc[sym]['gap'] * 100:.1f} %",
                                    kind="signal")
                    if p is not None:
                        self._manage(ts, bar, entering=True)
        # 2) offene Position verwalten
        elif self.acc.pos is not None:
            bar = self._bar(today, self.acc.pos.sym, ts)
            if bar is not None:
                if flat:
                    self.acc.sell(iso, float(bar["open"]), "Tagesende", "market")
                else:
                    self.acc.pos.bars_held += 1
                    self._manage(ts, bar, entering=False)
        # 3) neues Signal suchen
        if self.acc.pos is None and not self.pending and ENTRY_FROM <= ts.time() <= ENTRY_TO and not flat:
            if self.orc is None:
                self._compute_or(today)
            best, best_rank = "", -1.0
            for s, o in self.orc.items():
                if not o["ok"]:
                    continue
                g = today.get(s)
                if g is None or ts not in g.index:
                    continue
                upto = g[g.index <= ts]
                bar = upto.iloc[-1]
                tp_ = (upto["high"] + upto["low"] + upto["close"]) / 3
                vwap = float((tp_ * upto["volume"]).sum() / max(float(upto["volume"].sum()), 1e-9))
                slot_vol = self.base[s].get("slot_vol", {}).get(ts.strftime("%H:%M"), o["bar_vol"])
                if bar["close"] > o["orh"] and bar["volume"] >= BAR_VOL_MULT * slot_vol and bar["close"] > vwap:
                    rank = o["rvol"] * max(o["gap"], 0.001)
                    if rank > best_rank:
                        best, best_rank = s, rank
            self.pending = best
        if self.acc.pos is not None:
            mark = self._bar(today, self.acc.pos.sym, ts)
            if mark is not None:
                self.acc.pos.last = float(mark["close"])

    def _manage(self, ts, bar, entering: bool) -> None:
        p = self.acc.pos
        iso = ts.isoformat()
        o, h, l = float(bar["open"]), float(bar["high"]), float(bar["low"])
        if not entering and o <= p.stop:
            self.acc.sell(iso, o, "Stop (Luecke)", "gap")
            return
        if l <= p.stop:
            self.acc.sell(iso, p.stop, "Stop", "stop")
            return
        if h >= p.tp:
            self.acc.sell(iso, max(p.tp, o) if not entering else p.tp, "Ziel 2,5R", "limit")
            return
        p.hi = max(p.hi, h)
        if p.hi >= p.entry + BE_R * (p.entry - p.init_stop):
            p.stop = max(p.stop, p.entry)
        p.last = float(bar["close"])

    # -- Speichern --------------------------------------------------------
    def to_dict(self) -> dict:
        return dict(day=self.day, base=self.base, orc=self.orc, last_ts=self.last_ts, pending=self.pending,
                    flat_at=self.flat_at)

    def load(self, d: dict) -> None:
        self.day = d.get("day", "")
        self.base = d.get("base", {}) or {}
        self.orc = d.get("orc")
        self.last_ts = d.get("last_ts", "")
        self.pending = d.get("pending", "")
        self.flat_at = d.get("flat_at", "")


def split_days(data: dict[str, pd.DataFrame]) -> list[date]:
    days = set()
    for g in data.values():
        days |= set(g.index.date)
    return sorted(days)


def run_intraday_backtest(data: dict[str, pd.DataFrame], account: Account | None = None) -> Account:
    acc = account or Account()
    eng = IntradayEngine(acc)
    # Tage je Titel einmal aufteilen; start_day braucht nur die letzten 10 Vortage (schneller als alle Daten)
    je_tag = {s: {d: x for d, x in g.groupby(g.index.date)} for s, g in data.items()}
    days = split_days(data)
    for k, d in enumerate(days):
        today = {s: v[d] for s, v in je_tag.items() if d in v}
        vor = days[max(0, k - 11):k]
        hist = {s: pd.concat([v[x] for x in vor if x in v]) for s, v in je_tag.items() if any(x in v for x in vor)}
        eng.start_day(d, hist)
        eng.on_bars(today)
        eng.end_day({s: float(g["close"].iloc[-1]) for s, g in today.items()})
        acc.equity.append((str(d), round(acc.value(), 4)))
    return acc
