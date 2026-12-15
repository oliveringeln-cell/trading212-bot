"""Zwei kurze Intraday-Taktiken auf 5-Minuten-Kerzen, beide long UND short (Zeiten ET, Kerzen-Startzeit).

Jede Taktik liefert nur Signale. Fuellung, Groesse, Kosten, Stops und Tagesziel macht sim/tagesziel/kern.py.
Ein Signal ist ein dict: sym, side (+1/-1), stop (Kurs), tp (Kurs) oder tp_r (Ziel in R), be_r, max_bars, note.
Die Regeln wurden vorab festgelegt und NICHT an die 60 Tage angepasst (keine Parameter-Suche).

(a) VWAP-Rueckkehr  `vwap_rueckkehr`
    Idee: Ueberdehnt sich ein Titel weit vom Tages-VWAP weg und dreht, laeuft er oft zum VWAP zurueck.
    - Signal 10:30-15:00. VWAP und Band-Breite sigma (volumengewichtete Streuung des typischen Kurses um den VWAP)
      aus allen Kerzen des Tages bis jetzt.
    - Long: Tief der Kerze unter VWAP - 2 sigma, Kerze schliesst gruen (Schluss > Eroeffnung) und unter dem VWAP.
      Short spiegelbildlich: Hoch ueber VWAP + 2 sigma, Kerze schliesst rot und ueber dem VWAP.
    - Stop: hinter dem Extrem der Signalkerze plus 0,1 %. Ziel: der VWAP zum Signalzeitpunkt (Limit).
    - Chance/Risiko mindestens 1,0. Zeitlimit 12 Kerzen (1 Stunde).
    - Sicherer Modus: Ueberdehnung mindestens 2,5 sigma und Chance/Risiko mindestens 1,5.
    - Bei mehreren Signalen: groesste Ueberdehnung in sigma.

(b) ORB beidseitig  `orb_beidseitig`
    Opening-Range-Breakout wie sim/intraday.py, aber in beide Richtungen und mit engerem Stop.
    - Range 9:30-9:55 (6 Kerzen): ORH/ORL. Breite 0,5-3,0 %. Range-Volumen >= 1,3x Mittel der letzten 10 Tage.
    - Signal 10:00-11:55. Long: Schluss ueber ORH, ueber dem VWAP, Kerzenvolumen >= 1,5x Mittel derselben Uhrzeit.
      Short: Schluss unter ORL, unter dem VWAP, gleiches Volumen. Je Titel und Richtung nur ein Ausbruch am Tag.
    - Stop: Mitte der Range. Ziel 2R (Limit), bei +1R Stop auf Einstieg. Ausstieg spaetestens 15 Min. vor Schluss.
    - Sicherer Modus: Range-Volumen >= 2,0x und Gap in Ausbruchsrichtung.
    - Bei mehreren Signalen: hoechstes Range-Volumen x Ausbruchsvolumen.
"""
from __future__ import annotations

from datetime import date, time as dtime

import numpy as np
import pandas as pd


def _vwap_arrays(g: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Laufender VWAP und sigma je Kerze (nur Kerzen bis einschliesslich dieser, kein Blick in die Zukunft)."""
    tp = ((g["high"] + g["low"] + g["close"]) / 3).to_numpy()
    v = np.maximum(g["volume"].to_numpy(), 1.0)
    cv = np.cumsum(v)
    vwap = np.cumsum(tp * v) / cv
    var = np.cumsum(tp * tp * v) / cv - vwap * vwap
    return vwap, np.sqrt(np.maximum(var, 0.0))


class _Basis:
    kind = "intraday"
    min_stop = 0.003          # Stop-Abstand mindestens 0,3 % ...
    max_stop = 0.015          # ... und hoechstens 1,5 % vom Einstieg

    def __init__(self):
        self._cache: dict = {}

    def _vw(self, sym: str, g: pd.DataFrame):
        key = (sym, len(g), g.index[-1] if len(g) else None)
        c = self._cache.get(sym)
        if c is None or c[0] != key:
            c = (key, *_vwap_arrays(g))
            self._cache[sym] = c
        return c[1], c[2]

    def prepare_day(self, d: date, hist: dict[str, pd.DataFrame]) -> dict:
        self._cache = {}
        return {}

    @classmethod
    def run(cls, daten5m, konto=None, regeln=None):
        """Fuer das Taktik-Labor (sim/lab): Backtest ueber 5-Minuten-Kerzen."""
        from sim.tagesziel.kern import run_backtest
        return run_backtest(cls(), daten5m, konto, regeln)


class VwapRueckkehr(_Basis):
    key = "vwap_rueckkehr"
    title = "VWAP-Rückkehr long/short (5 Min.)"
    entry_from, entry_to = dtime(10, 30), dtime(15, 0)
    K, K_SICHER = 2.0, 2.5
    RR_MIN, RR_SICHER = 1.0, 1.5
    PUFFER = 0.001
    MAX_BARS = 12

    def signal(self, ts: pd.Timestamp, today: dict[str, pd.DataFrame], base: dict, sicher: bool) -> dict | None:
        k = self.K_SICHER if sicher else self.K
        rr_min = self.RR_SICHER if sicher else self.RR_MIN
        best, best_q = None, 0.0
        for s, g in today.items():
            if ts not in g.index:
                continue
            i = g.index.get_loc(ts)
            if i < 6:
                continue
            vwap, sig = self._vw(s, g)
            vw, sd = float(vwap[i]), float(sig[i])
            if sd <= 0:
                continue
            o, h, l, c = (float(g[x].iloc[i]) for x in ("open", "high", "low", "close"))
            side = 0
            if l < vw - k * sd and c > o and c < vw:
                side, stop, ext = 1, l * (1 - self.PUFFER), (vw - l) / sd
            elif h > vw + k * sd and c < o and c > vw:
                side, stop, ext = -1, h * (1 + self.PUFFER), (h - vw) / sd
            if not side:
                continue
            risk, reward = (c - stop) * side, (vw - c) * side
            if risk <= 0 or reward / risk < rr_min:
                continue
            if ext > best_q:
                best_q = ext
                best = dict(sym=s, side=side, stop=stop, tp=vw, max_bars=self.MAX_BARS,
                            note=f"{'long' if side > 0 else 'short'}, {ext:.1f} sigma vom VWAP")
        return best


class OrbBeidseitig(_Basis):
    key = "orb_beidseitig"
    title = "ORB beidseitig long/short (5 Min.)"
    entry_from, entry_to = dtime(10, 0), dtime(11, 55)
    OR_BARS = 6
    WIDTH_MIN, WIDTH_MAX = 0.005, 0.030
    RVOL_MIN, RVOL_SICHER = 1.3, 2.0
    BAR_VOL = 1.5
    TP_R, BE_R = 2.0, 1.0

    def prepare_day(self, d: date, hist: dict[str, pd.DataFrame]) -> dict:
        """Volumen-Basis aus den letzten 10 Handelstagen (mind. 5) und Vortagesschluss."""
        self._cache = {}
        self.orc: dict | None = None
        base: dict = {"_used": []}        # bereits gehandelte Ausbrueche (Titel, Richtung), wird mitgespeichert
        for s, g in hist.items():
            g = g[g.index.date < d]
            if g.empty:
                continue
            days = sorted(set(g.index.date))[-10:]
            h = g[pd.Index(g.index.date).isin(days)]
            orv = [float(x["volume"].iloc[:self.OR_BARS].sum()) for _, x in h.groupby(h.index.date)
                   if len(x) >= self.OR_BARS]
            if len(orv) < 5:
                continue
            slot = h.groupby(h.index.strftime("%H:%M"))["volume"].mean()
            base[s] = dict(or_vol=sum(orv) / len(orv), prev_close=float(h["close"].iloc[-1]),
                           slot={k: float(v) for k, v in slot.items()})
        return base

    def _or(self, today, base) -> dict:
        out = {}
        for s, g in today.items():
            b = base.get(s)
            x = g[g.index.time < dtime(10, 0)]
            if b is None or len(x) < self.OR_BARS or b["or_vol"] <= 0:
                continue
            x = x.iloc[:self.OR_BARS]
            orh, orl = float(x["high"].max()), float(x["low"].min())
            out[s] = dict(orh=orh, orl=orl, width=(orh - orl) / orh, rvol=float(x["volume"].sum()) / b["or_vol"],
                          gap=float(x["open"].iloc[0]) / b["prev_close"] - 1)
        return out

    def signal(self, ts: pd.Timestamp, today: dict[str, pd.DataFrame], base: dict, sicher: bool) -> dict | None:
        if getattr(self, "orc", None) is None:
            self.orc = self._or(today, base)
        used = base.setdefault("_used", [])
        rv_min = self.RVOL_SICHER if sicher else self.RVOL_MIN
        best, best_q = None, 0.0
        for s, o in self.orc.items():
            g = today.get(s)
            if g is None or ts not in g.index:
                continue
            if not (self.WIDTH_MIN <= o["width"] <= self.WIDTH_MAX) or o["rvol"] < rv_min:
                continue
            i = g.index.get_loc(ts)
            vwap, _ = self._vw(s, g)
            c, v = float(g["close"].iloc[i]), float(g["volume"].iloc[i])
            slot = base[s]["slot"].get(ts.strftime("%H:%M"))
            if not slot or v < self.BAR_VOL * slot:
                continue
            side = 1 if (c > o["orh"] and c > vwap[i]) else -1 if (c < o["orl"] and c < vwap[i]) else 0
            if not side or [s, side] in used:
                continue
            if sicher and o["gap"] * side <= 0:
                continue
            q = o["rvol"] * v / slot
            if q > best_q:
                best_q = q
                best = dict(sym=s, side=side, stop=(o["orh"] + o["orl"]) / 2, tp_r=self.TP_R, be_r=self.BE_R,
                            note=f"{'long' if side > 0 else 'short'}, RVOL {o['rvol']:.1f}, Gap {o['gap'] * 100:+.1f} %")
        if best:
            used.append([best["sym"], best["side"]])
        return best


TAKTIKEN = [VwapRueckkehr, OrbBeidseitig]
