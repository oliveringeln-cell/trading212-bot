"""Gemeinsamer Kern: Konto, Kosten, Positionsgroesse und die Tages-Engine.

Gleicher Code fuer Backtest und Papierhandel, damit beide dasselbe rechnen.

Kosten je Richtung: FX-Gebuehr 0,15 % (Trading 212, US-Titel) plus Slippage 0,10 %
(vorsichtig, Yahoo-Kurse sind verzoegert). Kauf: Preis * (1 + Slippage), Verkauf: Preis * (1 - Slippage),
die FX-Gebuehr kommt auf den Kurswert obendrauf bzw. geht davon ab.
Waehrungsschwankung EUR/USD wird nicht modelliert (Kurse zaehlen 1:1 als EUR, wie in backtest.py).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Optional

import pandas as pd

START_CAPITAL = 1000.0
RISK_PCT = 0.75          # Risiko pro Trade in % des Kontos
MAX_POS_PCT = 40.0       # hoechstens 40 % des Kontos je Position (wie Live-Bot)
FX_FEE = 0.0015          # 0,15 % je Richtung
SLIPPAGE = 0.0010        # 0,10 % je Richtung
QTY_STEP = 0.0001        # Bruchteilaktien
MIN_ORDER_EUR = 1.0


@dataclass
class Order:
    """Kaufauftrag fuer den naechsten Handelstag bzw. die naechste Kerze."""
    sym: str
    kind: str                       # 'open' = zum Eroeffnungskurs, 'stop' = Kauf-Stop am Trigger
    rank: float = 0.0               # hoeher = bevorzugt
    trigger: Optional[float] = None  # fuer 'stop'
    max_entry: Optional[float] = None  # Einstieg verfaellt, wenn der Kurs darueber liegt
    stop: Optional[float] = None    # absoluter Stop
    stop_atr: Optional[float] = None  # oder Stop = Einstieg - stop_atr * atr
    atr: float = 0.0
    signal_date: str = ""
    note: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Position:
    sym: str
    entry_date: str
    entry: float          # Kurs ohne Kosten
    qty: float
    stop: float
    init_stop: float
    risk_eur: float       # geplanter Verlust bis zum Stop in EUR, inkl. Kosten (= 1R)
    cost_eur: float       # bezahlt inkl. Slippage und FX
    tp: Optional[float] = None
    atr: float = 0.0
    hi: float = 0.0
    last: float = 0.0
    flag_exit: str = ""   # Grund fuer Ausstieg zum naechsten Eroeffnungskurs
    bars_held: int = 0
    note: str = ""
    extra: dict = field(default_factory=dict)


def risk_per_share(entry: float, stop: float, slip: float = SLIPPAGE, fx: float = FX_FEE) -> float:
    """Verlust je Aktie bei Stop, inkl. Slippage und FX auf beiden Seiten."""
    return entry * (1 + slip) * (1 + fx) - stop * (1 - slip) * (1 - fx)


class Account:
    def __init__(self, capital: float = START_CAPITAL, slippage: float | None = None, executor=None,
                 fx: float | None = None):
        """executor (optional, sim/lab/ausfuehrung.py): rechnet Kauf- und Verkaufskurse mit Verzoegerung,
        Spread und Schwankungsaufschlag. Dann entfaellt die pauschale Slippage (slippage = 0)."""
        self.executor = executor
        self.fx = FX_FEE if fx is None else fx   # Waehrungsgebuehr je Richtung (Kostenschwelle: sim/lab/kosten.py)
        self.slippage = (0.0 if executor is not None else SLIPPAGE) if slippage is None else slippage
        self.start = capital
        self.cash = capital
        self.pos: Optional[Position] = None
        self.trades: list[dict] = []
        self.equity: list[tuple[str, float]] = []

    # -- Kennzahlen -------------------------------------------------------
    def value(self, mark: Optional[float] = None) -> float:
        if self.pos is None:
            return self.cash
        px = mark if mark is not None else self.pos.last
        aus = self.slippage
        if self.executor is not None:   # Ausstiegskosten des Modells: halber Spread (sonst wirkt der Drawdown zu klein)
            aus += float(getattr(self.executor, "p", {}).get("spread_bps", 0.0)) / 2 / 1e4
        return self.cash + self.pos.qty * px * (1 - aus) * (1 - self.fx)

    # -- Kauf/Verkauf -----------------------------------------------------
    def size(self, entry: float, stop: float) -> float:
        """Stueckzahl: Risiko 0,75 % des Kontos bis zum Stop, gedeckelt auf 40 % und das Bargeld."""
        if entry <= 0 or stop >= entry:
            return 0.0
        eq = self.value()
        buy_px = entry * (1 + self.slippage)
        per_share_risk = risk_per_share(entry, stop, self.slippage, self.fx)
        q = min(eq * RISK_PCT / 100 / per_share_risk,
                eq * MAX_POS_PCT / 100 / buy_px,
                self.cash * 0.99 / (buy_px * (1 + self.fx)))
        q = math.floor(q / QTY_STEP + 1e-9) * QTY_STEP
        if q <= 0 or q * entry < MIN_ORDER_EUR:
            return 0.0
        return q

    def buy(self, sym: str, when: str, entry: float, stop: float, tp: Optional[float] = None, atr: float = 0.0,
            note: str = "", extra: Optional[dict] = None, kind: str = "market",
            max_entry: Optional[float] = None) -> Optional[Position]:
        """kind sagt dem Ausfuehrungsmodell, wie gekauft wird: 'open' (Auftrag zur Eroeffnung),
        'stop' (Kauf-Stop am Kurs entry ausgeloest), 'signal' (Marktorder nach einem Signal, mit Datenverzoegerung),
        'market' (Marktorder zum Zeitpunkt when)."""
        if self.pos is not None:
            return None
        ref = entry
        if self.executor is not None:
            px = self.executor.buy(sym, when, kind, entry)
            entry = ref if px is None else px
        # Kein Kauf, wenn der (modellierte) Kaufkurs unter dem Stop oder ueber der Preisgrenze liegt oder das Geld nicht reicht
        zu_teuer = self.executor is not None and (stop >= entry or (max_entry is not None and entry > max_entry))
        q = 0.0 if zu_teuer else self.size(entry, stop)
        if q <= 0:
            if hasattr(self.executor, "verwerfen"):
                self.executor.verwerfen()               # sonst zaehlt dieser Kauf in der Kostenstatistik mit
            return None
        cost = q * entry * (1 + self.slippage) * (1 + self.fx)
        self.cash -= cost
        self.pos = Position(sym=sym, entry_date=when, entry=entry, qty=q, stop=stop, init_stop=stop,
                            risk_eur=q * risk_per_share(entry, stop, self.slippage, self.fx), cost_eur=cost, tp=tp, atr=atr,
                            hi=entry, last=entry, note=note, extra={**(extra or {}), "ref_entry": ref})
        return self.pos

    def sell(self, when: str, px: float, why: str, kind: str = "market") -> dict:
        """kind: 'open' (Verkauf zur Eroeffnung), 'gap' (Broker-Stop bei Kursluecke -> Eroeffnungskurs),
        'stop' (Broker-Stop ausgeloest), 'limit' (Ziel als Limit, genau zum Kurs), 'market'."""
        p = self.pos
        assert p is not None
        ref = px
        if self.executor is not None:
            ex = self.executor.sell(p.sym, when, kind, px)
            px = ref if ex is None else ex
        proceeds = p.qty * px * (1 - self.slippage) * (1 - self.fx)
        self.cash += proceeds
        pnl = proceeds - p.cost_eur
        fees = p.qty * p.entry * (1 + self.slippage) * self.fx + p.qty * px * (1 - self.slippage) * self.fx
        ref_in = float(p.extra.get("ref_entry", p.entry))
        # Ausfuehrungskosten = pauschale Slippage oder (mit Ausfuehrungsmodell) Abstand zum Referenzkurs
        slip = p.qty * p.entry * self.slippage + p.qty * px * self.slippage + p.qty * ((p.entry - ref_in) + (ref - px))
        t = dict(sym=p.sym, entry_time=p.entry_date, exit_time=when, entry=round(p.entry, 4), exit=round(px, 4),
                 qty=round(p.qty, 4), init_stop=round(p.init_stop, 4), pnl_eur=round(pnl, 4),
                 r=round(pnl / p.risk_eur, 3) if p.risk_eur > 0 else 0.0, fees_eur=round(fees, 4),
                 slippage_eur=round(slip, 4), bars=p.bars_held, why=why, note=p.note,
                 ref_entry=round(ref_in, 4), ref_exit=round(ref, 4))
        self.trades.append(t)
        self.pos = None
        return t

    # -- Speichern --------------------------------------------------------
    def to_dict(self) -> dict:
        # Kostensaetze mitspeichern. Mit Ausfuehrungsmodell nicht: das Modell wird nicht gespeichert, nach dem Laden gilt der Standard.
        kosten = {} if self.executor is not None else dict(slippage=self.slippage, fx=self.fx)
        return dict(start=self.start, cash=self.cash, pos=asdict(self.pos) if self.pos else None, **kosten)

    @classmethod
    def from_dict(cls, d: dict, trades: list[dict] | None = None) -> "Account":
        a = cls(d.get("start", START_CAPITAL), slippage=d.get("slippage"), fx=d.get("fx"))   # fehlt in alten Dateien: Standard
        a.cash = float(d["cash"])
        a.pos = Position(**d["pos"]) if d.get("pos") else None
        a.trades = list(trades or [])
        return a


def ds(ts) -> str:
    """Datum als JJJJ-MM-TT."""
    return str(pd.Timestamp(ts).date())


# ---------------------------------------------------------------------------
class DailyEngine:
    """Tages-Taktik: verarbeitet einen abgeschlossenen Handelstag nach dem anderen.

    Ablauf je Tag d (Kerze d ist fertig):
      1) offene Position mit Kerze d verwalten: Ausstieg zum Eroeffnungskurs (Flag von gestern),
         Gap unter den Stop -> Eroeffnungskurs, Tief <= Stop -> Stop-Kurs, Hoch >= Ziel -> Ziel.
      2) Auftraege von gestern fuellen (Eroeffnung bzw. Kauf-Stop), dann gleiche Kerze gegen Stop/Ziel pruefen.
      3) Nach Schluss: Taktik zieht Stop nach / setzt Ausstiegs-Flag (wirkt ab morgen).
      4) Ohne Position: neue Auftraege fuer morgen aus der Taktik.
    Stop und Ziel gleichzeitig in einer Kerze -> Stop (pessimistisch).
    """

    def __init__(self, tactic, account: Account):
        self.t = tactic
        self.acc = account
        self.pending: list[Order] = []
        self.last_exit: dict[str, str] = {}

    def _exit_checks(self, d: str, bar, entering: bool) -> bool:
        p = self.acc.pos
        o, h, l = float(bar["open"]), float(bar["high"]), float(bar["low"])
        if not entering:
            if p.flag_exit:
                self._close(d, o, p.flag_exit, "open")
                return True
            if o <= p.stop:
                self._close(d, o, "Stop (Gap)", "gap")
                return True
        if l <= p.stop:
            self._close(d, p.stop, "Stop", "stop")
            return True
        if p.tp is not None and h >= p.tp:
            self._close(d, max(p.tp, o) if not entering else p.tp, "Ziel", "limit")
            return True
        return False

    def _close(self, d: str, px: float, why: str, kind: str = "market") -> None:
        sym = self.acc.pos.sym
        self.acc.sell(d, px, why, kind)
        self.last_exit[sym] = d

    def _fill(self, d: str, bars: dict) -> None:
        for o in sorted(self.pending, key=lambda x: -x.rank):
            if self.acc.pos is not None:
                break
            bar = bars.get(o.sym)
            if bar is None:
                continue
            op, hi = float(bar["open"]), float(bar["high"])
            if o.kind == "open":
                entry, how = op, "open"
            else:  # Kauf-Stop
                if hi < o.trigger:
                    continue
                entry = max(op, o.trigger)
                how = "open" if op >= o.trigger else "stop"   # Luecke ueber den Trigger -> zur Eroeffnung
            if o.max_entry is not None and entry > o.max_entry:
                continue
            stop = o.stop if o.stop is not None else entry - float(o.stop_atr) * o.atr
            if stop >= entry:
                continue
            tp = self.t.target(entry, stop, o)
            p = self.acc.buy(o.sym, d, entry, stop, tp=tp, atr=o.atr, note=o.note, extra=o.extra, kind=how,
                             max_entry=o.max_entry)
            if p is None:
                continue
            if not self._exit_checks(d, bar, entering=True):
                p.last = float(bar["close"])
                p.hi = max(p.hi, float(bar["high"]))
        self.pending = []

    def process_day(self, d, ind: dict[str, pd.DataFrame]) -> None:
        dt = pd.Timestamp(d)
        dstr = ds(dt)
        bars = {s: df.loc[dt] for s, df in ind.items() if dt in df.index}
        p = self.acc.pos
        if p is not None and p.entry_date < dstr and p.sym in bars:
            p.bars_held += 1
            if not self._exit_checks(dstr, bars[p.sym], entering=False):
                p.hi = max(p.hi, float(bars[p.sym]["high"]))
                p.last = float(bars[p.sym]["close"])
        if self.pending:
            self._fill(dstr, bars)
        p = self.acc.pos
        if p is not None and p.sym in ind and dt in ind[p.sym].index:
            self.t.on_close(p, ind[p.sym], ind[p.sym].index.get_loc(dt))
        if self.acc.pos is None:
            self.pending = self.t.signals(dt, ind, self)
        self.acc.equity.append((dstr, round(self.acc.value(), 4)))

    # -- Speichern --------------------------------------------------------
    def to_dict(self) -> dict:
        return dict(pending=[asdict(o) for o in self.pending], last_exit=self.last_exit)

    def load(self, d: dict) -> None:
        self.pending = [Order(**o) for o in d.get("pending", [])]
        self.last_exit = dict(d.get("last_exit", {}))
