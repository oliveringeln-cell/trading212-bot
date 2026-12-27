"""Kern des Tagesziel-Bots: Konto mit Long und Short, Tagesziel-Steuerung und die 5-Minuten-Engine.

Gleicher Code fuer Backtest und Papierhandel.

KOSTEN (je Richtung, also bei Kauf UND bei Verkauf):
  - FX-Gebuehr 0,15 % und Slippage 0,10 %, wie im Kern sim/engine.py.
  - Short zusaetzlich 0,05 % je Richtung als Aufschlag fuer die breitere CFD-Spanne. Short geht bei
    Trading 212 nur im CFD-Konto, nicht im Invest-Konto. Leihgebuehr bzw. Finanzierung faellt dort nur
    fuer Positionen ueber Nacht an; der Bot haelt nie ueber Nacht, also keine Leihgebuehr. Annahme, ungeprueft.
  Eine Rundreise (Kauf + Verkauf) kostet so rund 0,5 % des Positionswerts, short rund 0,6 %.
  Bei einer Position von 100 % des Kontos sind das 0,5 % des Kontos je Trade, also das Fuenffache des Tagesziels.

TAGESZIEL-STEUERUNG (Werte unten, Begruendung im Bericht):
  Phase "angriff": bis der Tag +0,10 % nach Kosten erreicht. Risiko 1,0 % je Trade (statt 0,75 %).
  Phase "sicher":  Ziel erreicht. Risiko hoechstens 0,25 % und nie mehr als der Abstand zur Gewinnsicherung
                   (+0,05 %), Stop enger (70 % des normalen Abstands), nur Signale hoher Guete.
                   Faellt der Tag (offene Position zum Liquidationswert) unter +0,05 %: alles zu, Handel aus.
                   Laeuft beim Erreichen des Ziels noch eine Position, wird ihr Stop auf den Kurs gezogen,
                   bei dem der Tag genau +0,05 % haette.
  Phase "aus":     Tagesverlust-Grenze -1,0 % erreicht, Gewinnsicherung gerissen, zu viele Trades oder Tagesende.
  Risiko je Trade ist ausserdem nie groesser als der Abstand zur Tagesverlust-Grenze.
  Keine Positionen ueber Nacht: 15 Minuten vor Schluss wird alles geschlossen.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date, time as dtime, timedelta
from typing import Optional

import pandas as pd

from sim.engine import FX_FEE, SLIPPAGE, QTY_STEP, MIN_ORDER_EUR, START_CAPITAL
from sim.marketdata import session_times

SHORT_EXTRA = 0.0005        # CFD-Spannen-Aufschlag je Richtung fuer Short (Annahme)

# Tagesziel-Steuerung (alles in % des Kontos zum Tagesbeginn)
ZIEL_PCT = 0.10
SICHERUNG_PCT = 0.05
VERLUST_GRENZE_PCT = -1.0
RISIKO_ANGRIFF_PCT = 1.0
RISIKO_SICHER_PCT = 0.25
STOP_SICHER_FAKTOR = 0.7     # Stop-Abstand im sicheren Modus: 70 % des normalen
MIN_RISIKO_PCT = 0.02        # darunter lohnt kein Trade mehr -> Handel aus
MAX_POS_PCT = 100.0          # hoechstens das ganze Konto, kein Hebel (auch short nicht)
MAX_TRADES_TAG = 6
KOSTEN_FILTER = 1.5          # Ziel-Abstand muss die Rundreise-Kosten mindestens 1,5-fach decken
FLAT_MIN = 15                # Minuten vor Schluss alles zu


@dataclass
class Kosten:
    fx: float = FX_FEE
    slip: float = SLIPPAGE
    short_extra: float = SHORT_EXTRA

    def fill(self, side: int, px: float, oeffnen: bool) -> float:
        """Ausfuehrungskurs: wer kauft, zahlt mehr, wer verkauft, bekommt weniger."""
        x = self.slip + (self.short_extra if side < 0 else 0.0)
        kauft = (side > 0) == oeffnen
        return px * (1 + x) if kauft else px * (1 - x)

    def rundreise_pct(self, side: int) -> float:
        """Kosten von Einstieg plus Ausstieg zum selben Kurs, in % des Positionswerts."""
        a, b = self.fill(side, 1.0, True), self.fill(side, 1.0, False)
        return (side * (a - b) + self.fx * (a + b)) * 100


OHNE_KOSTEN = Kosten(0.0, 0.0, 0.0)


@dataclass
class Pos:
    sym: str
    side: int                # +1 long, -1 short
    entry_time: str
    entry: float             # Kurs ohne Kosten
    entry_fill: float        # Kurs mit Slippage
    qty: float
    stop: float
    init_stop: float
    tp: Optional[float]
    risk_eur: float
    fee_entry: float
    phase: str = ""
    be_r: Optional[float] = None
    max_bars: Optional[int] = None
    bars: int = 0
    best: float = 0.0        # bester Kurs seit Einstieg (Hoch long, Tief short)
    last: float = 0.0
    note: str = ""


class Konto:
    def __init__(self, capital: float = START_CAPITAL, kosten: Kosten | None = None):
        self.start = capital
        self.bargeld = capital          # realisiertes Konto (Short ist ein CFD: Gewinn/Verlust wird verbucht)
        self.pos: Optional[Pos] = None
        self.trades: list[dict] = []
        self.k = kosten or Kosten()

    # -- Bewertung ---------------------------------------------------------
    def _pnl(self, p: Pos, px: float) -> tuple[float, float]:
        """Ergebnis (nach allen Kosten) und Ausstiegsgebuehr, wenn jetzt zu px geschlossen wuerde."""
        xf = self.k.fill(p.side, px, oeffnen=False)
        fee_exit = self.k.fx * p.qty * xf
        return p.side * p.qty * (xf - p.entry_fill) - p.fee_entry - fee_exit, fee_exit

    def value(self, mark: Optional[float] = None) -> float:
        if self.pos is None:
            return self.bargeld
        return self.bargeld + self._pnl(self.pos, self.pos.last if mark is None else mark)[0]

    def verlust_je_stueck(self, side: int, entry: float, stop: float) -> float:
        ef, xf = self.k.fill(side, entry, True), self.k.fill(side, stop, False)
        return side * (ef - xf) + self.k.fx * (ef + xf)

    def kurs_fuer_wert(self, ziel_wert: float) -> float:
        """Kurs, bei dem das Konto (mit offener Position) genau ziel_wert haette. Wert ist linear im Kurs."""
        p = self.pos
        v0, v1 = self.value(p.entry), self.value(p.entry * 1.01)
        slope = (v1 - v0) / (p.entry * 0.01)
        return p.entry + (ziel_wert - v0) / slope

    # -- Handel -----------------------------------------------------------
    def groesse(self, side: int, entry: float, stop: float, risiko_pct: float) -> float:
        if entry <= 0 or (stop - entry) * side >= 0:
            return 0.0
        eq = self.value()
        per = self.verlust_je_stueck(side, entry, stop)
        if per <= 0:
            return 0.0
        q = min(eq * risiko_pct / 100 / per, eq * MAX_POS_PCT / 100 / (self.k.fill(side, entry, True) * (1 + self.k.fx)))
        q = math.floor(q / QTY_STEP + 1e-9) * QTY_STEP
        if q <= 0 or q * entry < MIN_ORDER_EUR:
            return 0.0
        return q

    def eroeffnen(self, sym: str, side: int, when: str, entry: float, stop: float, risiko_pct: float,
                  tp: Optional[float] = None, **extra) -> Optional[Pos]:
        if self.pos is not None:
            return None
        q = self.groesse(side, entry, stop, risiko_pct)
        if q <= 0:
            return None
        ef = self.k.fill(side, entry, True)
        self.pos = Pos(sym=sym, side=side, entry_time=when, entry=entry, entry_fill=ef, qty=q, stop=stop,
                       init_stop=stop, tp=tp, risk_eur=q * self.verlust_je_stueck(side, entry, stop),
                       fee_entry=self.k.fx * q * ef, best=entry, last=entry, **extra)
        return self.pos

    def schliessen(self, when: str, px: float, why: str) -> dict:
        p = self.pos
        pnl, fee_exit = self._pnl(p, px)
        xf = self.k.fill(p.side, px, False)
        self.bargeld += pnl
        brutto = p.side * p.qty * (px - p.entry)
        t = dict(sym=p.sym, richtung="long" if p.side > 0 else "short", phase=p.phase, entry_time=p.entry_time,
                 exit_time=when, entry=round(p.entry, 4), exit=round(px, 4), qty=round(p.qty, 4),
                 init_stop=round(p.init_stop, 4), pnl_eur=round(pnl, 4), brutto_eur=round(brutto, 4),
                 kosten_eur=round(brutto - pnl, 4), fees_eur=round(p.fee_entry + fee_exit, 4),
                 r=round(pnl / p.risk_eur, 3) if p.risk_eur > 0 else 0.0, bars=p.bars, why=why, note=p.note)
        self.trades.append(t)
        self.pos = None
        return t

    def to_dict(self) -> dict:
        return dict(start=self.start, bargeld=self.bargeld, pos=asdict(self.pos) if self.pos else None)

    @classmethod
    def from_dict(cls, d: dict, trades: list[dict] | None = None, kosten: Kosten | None = None) -> "Konto":
        a = cls(d.get("start", START_CAPITAL), kosten)
        a.bargeld = float(d["bargeld"])
        a.pos = Pos(**d["pos"]) if d.get("pos") else None
        a.trades = list(trades or [])
        return a


# ---------------------------------------------------------------------------
@dataclass
class Regeln:
    """Steuerung als Paket, damit der Backtest Varianten rechnen kann (z. B. ohne Tagesziel)."""
    tagesziel: bool = True
    ziel_pct: float = ZIEL_PCT
    sicherung_pct: float = SICHERUNG_PCT
    verlust_grenze_pct: float = VERLUST_GRENZE_PCT
    risiko_angriff_pct: float = RISIKO_ANGRIFF_PCT
    risiko_sicher_pct: float = RISIKO_SICHER_PCT
    max_trades: int = MAX_TRADES_TAG


OHNE_TAGESZIEL = Regeln(tagesziel=False, risiko_angriff_pct=0.75, verlust_grenze_pct=-100.0)


class TageszielEngine:
    """Verarbeitet die 5-Minuten-Kerzen eines Tages nacheinander fuer EINE Taktik.

    Ablauf je Kerze (Startzeit ts, Kerze ist abgeschlossen):
      1) 15 Min. vor Schluss: offene Position zur Eroeffnung dieser Kerze schliessen, Phase "aus".
      2) Ausstiegs-Flag von der letzten Kerze (Gewinnsicherung, Verlustgrenze, Zeitlimit): zur Eroeffnung schliessen.
      3) Signal von der letzten Kerze zur Eroeffnung dieser Kerze fuellen, dann dieselbe Kerze gegen Stop/Ziel pruefen.
      4) Sonst offene Position: Luecke ueber den Stop -> Eroeffnung, Stop beruehrt -> Stop-Kurs, Ziel -> Ziel.
         Stop und Ziel in derselben Kerze -> Stop (pessimistisch).
      5) Tagesstand zum Schlusskurs der Kerze -> Phase wechseln (Ziel erreicht, Sicherung, Grenze).
      6) Ohne Position: neues Signal der Taktik suchen (Fuellung an der naechsten Kerze).
    Schnittstelle wie sim/intraday.py: start_day(tag, historie), on_bars(kerzen_des_tages), end_day(letzte_kurse).
    """

    def __init__(self, taktik, konto: Konto, regeln: Regeln | None = None):
        self.t = taktik
        self.acc = konto
        self.r = regeln or Regeln()
        self.day = ""
        self.base: dict = {}
        self.e0 = konto.value()
        self.phase = "aus"
        self.grund = ""
        self.ziel_erreicht = False
        self.n_trades = 0
        self.pending: dict | None = None
        self.flag_exit = ""
        self.last_ts = ""
        self.flat_at = ""
        self.tag_tief_pct = 0.0
        self.tag_hoch_pct = 0.0

    # -- Tag ---------------------------------------------------------------
    def start_day(self, d: date, hist: dict[str, pd.DataFrame]) -> None:
        self.end_day()
        self.day = str(d)
        self.base = self.t.prepare_day(d, hist)
        self.e0 = self.acc.value()
        self.phase = "angriff" if self.r.tagesziel else "normal"
        self.grund = ""
        self.ziel_erreicht = False
        self.n_trades = 0
        self.pending = None
        self.flag_exit = ""
        self.last_ts = ""
        self.tag_tief_pct = self.tag_hoch_pct = 0.0
        _, close = session_times(d)
        self.flat_at = (close - timedelta(minutes=FLAT_MIN)).isoformat()

    def end_day(self, last_px: dict[str, float] | None = None) -> None:
        """Sicherheitsnetz: nie ueber Nacht."""
        if self.acc.pos is not None:
            px = (last_px or {}).get(self.acc.pos.sym, self.acc.pos.last)
            self._close(self.last_ts or self.day, px, "Tagesende (Sicherheitsnetz)")
        self.pending = None
        if self.day:
            self._aus("Tagesende")

    def tag_pct(self) -> float:
        return (self.acc.value() / self.e0 - 1) * 100 if self.e0 > 0 else 0.0

    def ergebnis(self) -> dict:
        return dict(tag=self.day, start_eur=round(self.e0, 4), ende_eur=round(self.acc.value(), 4),
                    tag_pct=round(self.tag_pct(), 4), ziel_erreicht=self.ziel_erreicht, trades=self.n_trades,
                    phase=self.phase, grund=self.grund, tief_pct=round(self.tag_tief_pct, 4),
                    hoch_pct=round(self.tag_hoch_pct, 4))

    # -- Kerzen ------------------------------------------------------------
    def on_bars(self, today: dict[str, pd.DataFrame]) -> int:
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

    @staticmethod
    def _bar(today, sym, ts):
        g = today.get(sym)
        if g is None or ts not in g.index:
            return None
        return g.loc[ts]

    def _aus(self, grund: str) -> None:
        if self.phase != "aus":
            self.phase = "aus"
            self.grund = grund
        self.pending = None

    def _close(self, when: str, px: float, why: str) -> dict:
        t = self.acc.schliessen(when, px, why)
        return t

    def _risiko_pct(self) -> float:
        """Erlaubtes Risiko fuer den naechsten Trade in % des Kontos zum Tagesbeginn."""
        day = self.tag_pct()
        raum = day - self.r.verlust_grenze_pct          # Abstand zur Tagesverlust-Grenze
        if self.phase == "sicher":
            return min(self.r.risiko_sicher_pct, day - self.r.sicherung_pct, raum)
        return min(self.r.risiko_angriff_pct, raum)

    def _step(self, ts: pd.Timestamp, today: dict[str, pd.DataFrame]) -> None:
        iso = ts.isoformat()
        flat = iso >= self.flat_at
        p = self.acc.pos
        # 1) Tagesende
        if flat:
            self.pending = None
            if p is not None:
                bar = self._bar(today, p.sym, ts)
                if bar is not None:
                    self._close(iso, float(bar["open"]), "Tagesende")
            if self.acc.pos is None:
                self._aus("Tagesende")
            return
        # 2) Ausstiegs-Flag
        if p is not None and self.flag_exit:
            bar = self._bar(today, p.sym, ts)
            if bar is not None:
                self._close(iso, float(bar["open"]), self.flag_exit)
                self.flag_exit = ""
        # 3) Signal fuellen
        if self.pending and self.acc.pos is None:
            sig, self.pending = self.pending, None
            bar = self._bar(today, sig["sym"], ts)
            if bar is not None and self.phase != "aus":
                self._fill(sig, ts, bar)
        # 4) Position verwalten
        elif self.acc.pos is not None:
            bar = self._bar(today, self.acc.pos.sym, ts)
            if bar is not None:
                self.acc.pos.bars += 1
                self._manage(ts, bar, entering=False)
        # 5) Phase pruefen
        self._phase_check()
        # 6) neues Signal
        if (self.acc.pos is None and not self.pending and self.phase != "aus"
                and self.t.entry_from <= ts.time() <= self.t.entry_to):
            if self.n_trades >= self.r.max_trades:
                self._aus(f"{self.r.max_trades} Trades erreicht")
            elif self._risiko_pct() < MIN_RISIKO_PCT:
                self._aus("Risiko-Spielraum aufgebraucht")
            else:
                self.pending = self.t.signal(ts, today, self.base, sicher=self.phase == "sicher")

    def _fill(self, sig: dict, ts, bar) -> None:
        side, entry = sig["side"], float(bar["open"])
        stop, tp = float(sig["stop"]), sig.get("tp")
        dist = (entry - stop) * side
        if self.phase == "sicher":
            dist *= STOP_SICHER_FAKTOR
            stop = entry - side * dist
        if dist <= 0 or not (self.t.min_stop <= dist / entry <= self.t.max_stop):
            return
        if sig.get("tp_r") is not None:
            tp = entry + side * sig["tp_r"] * dist
        if tp is not None and (float(tp) - entry) * side < KOSTEN_FILTER * self.acc.k.rundreise_pct(side) / 100 * entry:
            return                                       # Ziel bezahlt die Kosten nicht
        p = self.acc.eroeffnen(sig["sym"], side, ts.isoformat(), entry, stop, self._risiko_pct(), tp=tp,
                               phase=self.phase, be_r=sig.get("be_r"), max_bars=sig.get("max_bars"),
                               note=sig.get("note", ""))
        if p is None:
            return
        self.n_trades += 1
        if self.phase == "sicher":
            self._sicherung_stop()
        self._manage(ts, bar, entering=True)

    def _manage(self, ts, bar, entering: bool) -> None:
        p = self.acc.pos
        iso = ts.isoformat()
        s = p.side
        o, h, l, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
        adverse, favor = (l, h) if s > 0 else (h, l)
        if not entering and (o - p.stop) * s <= 0:
            self._close(iso, o, "Stop (Luecke)")
            return
        if (adverse - p.stop) * s <= 0:
            self._close(iso, p.stop, "Stop")
            return
        if p.tp is not None and (favor - p.tp) * s >= 0:
            px = p.tp if entering else (max(p.tp, o) if s > 0 else min(p.tp, o))
            self._close(iso, px, "Ziel")
            return
        p.best = max(p.best, h) if s > 0 else min(p.best, l)
        if p.be_r is not None and (p.best - p.entry) * s >= p.be_r * (p.entry - p.init_stop) * s:
            p.stop = max(p.stop, p.entry) if s > 0 else min(p.stop, p.entry)
        p.last = c
        if p.max_bars is not None and p.bars >= p.max_bars:
            self.flag_exit = "Zeitlimit"

    def _sicherung_stop(self) -> None:
        """Stop der offenen Position mindestens auf den Kurs, bei dem der Tag +Sicherung haette."""
        p = self.acc.pos
        px = self.acc.kurs_fuer_wert(self.e0 * (1 + self.r.sicherung_pct / 100))
        p.stop = max(p.stop, px) if p.side > 0 else min(p.stop, px)

    def _phase_check(self) -> None:
        day = self.tag_pct()
        self.tag_tief_pct = min(self.tag_tief_pct, day)
        self.tag_hoch_pct = max(self.tag_hoch_pct, day)
        if not self.r.tagesziel:
            if day <= self.r.verlust_grenze_pct:
                self._grenze("Tagesverlust-Grenze")
            return
        if self.phase == "angriff" and day >= self.r.ziel_pct:
            self.phase = "sicher"
            self.ziel_erreicht = True
            if self.acc.pos is not None:
                self._sicherung_stop()
        if self.phase == "sicher" and day < self.r.sicherung_pct:
            self._grenze("Gewinnsicherung +%.2f %% unterschritten" % self.r.sicherung_pct)
        elif self.phase != "aus" and day <= self.r.verlust_grenze_pct:
            self._grenze("Tagesverlust-Grenze %.1f %%" % self.r.verlust_grenze_pct)

    def _grenze(self, grund: str) -> None:
        if self.acc.pos is not None and not self.flag_exit:
            self.flag_exit = grund
        self._aus(grund)

    # -- Speichern --------------------------------------------------------
    STATE = ("day", "base", "e0", "phase", "grund", "ziel_erreicht", "n_trades", "pending", "flag_exit", "last_ts",
             "flat_at", "tag_tief_pct", "tag_hoch_pct")

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.STATE}

    def load(self, d: dict) -> None:
        for k in self.STATE:
            if k in d:
                setattr(self, k, d[k])


# ---------------------------------------------------------------------------
def split_days(data: dict[str, pd.DataFrame], min_bars: int = 70) -> list[date]:
    """Handelstage mit vollstaendigen Kerzen (verkuerzte Tage: mind. 36 Kerzen)."""
    cnt: dict[date, int] = {}
    for g in data.values():
        for d, n in g.groupby(g.index.date).size().items():
            cnt[d] = max(cnt.get(d, 0), int(n))
    from sim.marketdata import EARLY_CLOSE
    return sorted(d for d, n in cnt.items() if n >= (36 if d in EARLY_CLOSE else min_bars))


def run_backtest(taktik, data: dict[str, pd.DataFrame], konto: Konto | None = None, regeln: Regeln | None = None,
                 skip_days: int = 10) -> tuple[Konto, list[dict]]:
    """Spielt alle vollstaendigen Tage durch. Die ersten skip_days dienen nur als Historie (Volumen-Basis)."""
    acc = konto or Konto()
    eng = TageszielEngine(taktik, acc, regeln)
    tage = []
    for d in split_days(data)[skip_days:]:
        today = {s: g[g.index.date == d] for s, g in data.items()}
        today = {s: g for s, g in today.items() if not g.empty}
        hist = {s: g[g.index.date < d] for s, g in data.items()}
        eng.start_day(d, hist)
        eng.on_bars(today)
        eng.end_day({s: float(g["close"].iloc[-1]) for s, g in today.items()})
        tage.append(eng.ergebnis())
    return acc, tage
