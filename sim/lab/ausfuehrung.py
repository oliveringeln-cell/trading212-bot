"""Ausfuehrungsmodell: Welcher Kurs kommt wirklich heraus, wenn die Taktik kauft oder verkauft?

Statt einer pauschalen Slippage rechnet das Modell jeden Auftrag einzeln:

  Signal  ->  Verzoegerung (Sekunden)  ->  Kurs zu diesem Zeitpunkt in der 1-Minuten-Kerze
          ->  plus halbe Geld-Brief-Spanne (zur Eroeffnung breiter)
          ->  plus Schwankungsaufschlag  z * sigma_je_Sekunde * Wurzel(Verzoegerung)

Auftragsarten (kind), wie sie die Engines uebergeben:
  Kauf:    'open'   Auftrag liegt vor Handelsbeginn, Ausfuehrung Eroeffnung + verzoegerung_s
           'stop'   Kauf-Stop: erste Minute mit Hoch >= Trigger, dann daten_verzoegerung_s + verzoegerung_s
           'signal' Intraday-Signal am Ende einer Kerze, dann daten_verzoegerung_s + verzoegerung_s
           'market' Marktorder sofort, nur verzoegerung_s
  Verkauf: 'open'   Verkauf zur Eroeffnung (Ausstiegs-Flag vom Vortag)
           'gap'    Broker-Stop bei Kursluecke: Eroeffnungskurs minus halbe Eroeffnungs-Spanne
           'stop'   Broker-Stop beruehrt: Stop-Kurs minus halbe Spanne minus doppelter Schwankungsaufschlag
           'limit'  Ziel als Limit-Order: genau der Limit-Kurs
           'market' Marktorder (z. B. Tagesende Intraday)

Ohne Minutendaten fuer den Tag (aeltere Jahre) faellt das Modell auf die Tageskerze zurueck:
Referenzkurs plus Spread plus Schwankungsaufschlag mit sigma aus der Tagesspanne.
Die FX-Gebuehr (0,15 % je Richtung) rechnet weiter das Konto (sim/engine.py).
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from sim.marketdata import ET, session_times

PARAM_FILE = Path(__file__).resolve().parent / "ausfuehrung.json"
PARKINSON = 0.6        # Spanne -> Standardabweichung (1 / (2 * Wurzel(ln 2)) ~ 0,6)


def lade_parameter(path: Path | None = None, **override) -> dict:
    p = json.loads(Path(path or PARAM_FILE).read_text(encoding="utf-8"))
    p = {k: v for k, v in p.items() if not k.startswith("_")}
    p.update({k: v for k, v in override.items() if v is not None})
    return p


class Ausfuehrung:
    def __init__(self, minuten: dict[str, pd.DataFrame] | None = None, tage: dict[str, pd.DataFrame] | None = None,
                 params: dict | None = None):
        """minuten: Kerzen je Titel (1 Min., notfalls 5 Min.), Index = Startzeit in ET.
        tage: Tageskerzen je Titel (Rueckfall ohne Minutendaten)."""
        self.p = params or lade_parameter()
        self.tage = tage or {}
        self.kauf_zeit: dict[str, tuple] = {}   # Titel -> (Tag, Ausfuehrungszeit des letzten Kaufs)
        self.min: dict[str, dict[date, tuple]] = {}
        for s, g in (minuten or {}).items():
            if g is None or g.empty:
                continue
            days = {}
            for d, x in g.groupby(g.index.date):
                st = x.index.asi8 // 10**9                       # Startzeit in Unix-Sekunden
                bar_s = int(np.median(np.diff(st))) if len(st) > 1 else 60
                bar_s = 300 if bar_s >= 300 else 60
                days[d] = (st, x["open"].to_numpy(float), x["high"].to_numpy(float), x["low"].to_numpy(float),
                           x["close"].to_numpy(float), bar_s)
            self.min[s] = days
        self.log: list[dict] = []

    # -- Hilfen -------------------------------------------------------------
    @staticmethod
    def _zeit(when) -> tuple[date, datetime | None]:
        """'JJJJ-MM-TT' -> (Tag, None = Eroeffnung), ISO-Zeitstempel -> (Tag, Zeitpunkt in ET)."""
        s = str(when)
        if len(s) <= 10:
            return date.fromisoformat(s[:10]), None
        t = pd.Timestamp(s)
        t = (t.tz_localize(ET) if t.tzinfo is None else t.tz_convert(ET)).to_pydatetime()
        return t.date(), t

    def _halbspread(self, d: date, t: datetime) -> float:
        o, _ = session_times(d)
        f = self.p["spread_faktor_eroeffnung"] if t < o + timedelta(minutes=self.p["eroeffnung_minuten"]) else 1.0
        return self.p["spread_bps"] * f / 2 / 1e4

    def _bar_at(self, sym: str, d: date, t: datetime):
        """Index der Kerze, die den Zeitpunkt t enthaelt (oder die letzte davor)."""
        day = self.min.get(sym, {}).get(d)
        if day is None:
            return None, None
        st = day[0]
        i = int(np.searchsorted(st, t.timestamp(), side="right")) - 1
        return day, i

    def kurs(self, sym: str, d: date, t: datetime) -> float | None:
        """Mittelkurs zum Zeitpunkt t: in der Kerze linear von Eroeffnung zu Schluss (einfachster Pfad)."""
        day, i = self._bar_at(sym, d, t)
        if day is None:
            return None
        st, o, h, l, c, bar_s = day
        if i < 0:
            return float(o[0])
        frac = min(max((t.timestamp() - st[i]) / bar_s, 0.0), 1.0)
        return float(o[i] + (c[i] - o[i]) * frac)

    def sigma_s(self, sym: str, d: date, t: datetime | None, ref: float) -> float:
        """Schwankung je Sekunde (relativ): aus der Minutenkerze, sonst aus der Tageskerze."""
        if t is not None:
            day, i = self._bar_at(sym, d, t)
            if day is not None:
                st, o, h, l, c, bar_s = day
                i = max(i, 0)
                mid = (h[i] + l[i]) / 2
                if mid > 0:
                    return PARKINSON * (h[i] - l[i]) / mid / math.sqrt(bar_s)
        g = self.tage.get(sym)
        if g is not None:
            ts = pd.Timestamp(d)
            if ts in g.index:
                r = g.loc[ts]
                return PARKINSON * float(r["high"] - r["low"]) / float(r["close"]) / math.sqrt(23400)
        return 0.02 * PARKINSON / math.sqrt(23400)       # Annahme 2 % Tagesspanne

    def _erste_minute(self, sym: str, d: date, ab: datetime, bis: datetime | None, preis: float, oben: bool):
        """Erste Kerze ab `ab`, deren Hoch >= preis (oben) bzw. Tief <= preis (unten)."""
        day = self.min.get(sym, {}).get(d)
        if day is None:
            return None
        st, o, h, l, c, bar_s = day
        a = ab.timestamp()
        b = bis.timestamp() if bis is not None else 1e18
        for i in range(len(st)):
            if st[i] + bar_s <= a or st[i] >= b:
                continue
            if (oben and h[i] >= preis) or (not oben and l[i] <= preis):
                return datetime.fromtimestamp(int(st[i]), ET), o[i]
        return None

    def _merke(self, sym, when, kind, seite, ref, px, verz):
        self.log.append(dict(sym=sym, zeit=str(when), art=kind, seite=seite, referenz=ref, kurs=px,
                             kosten_bp=(px / ref - 1) * 1e4 * (1 if seite == "kauf" else -1), verzoegerung_s=verz))

    # -- Kauf ---------------------------------------------------------------
    def buy(self, sym: str, when, kind: str, ref: float) -> float:
        d, t = self._zeit(when)
        oeff, _ = session_times(d)
        v, dv = self.p["verzoegerung_s"], self.p["daten_verzoegerung_s"]
        if kind == "open" or t is None and kind != "stop":
            verz, t_aus = v, (t or oeff) + timedelta(seconds=v)
        elif kind == "stop":
            hit = self._erste_minute(sym, d, t or oeff, None, ref, oben=True)
            verz = dv + v
            # Ausloesung im Schnitt mitten in der Minute, dann sieht der Bot es erst nach daten_verzoegerung_s
            # ohne Minutendaten: Ausloesung irgendwann im Tagesverlauf, Annahme eine Stunde nach Eroeffnung
            t_aus = (hit[0] + timedelta(seconds=30) if hit else (t or oeff + timedelta(hours=1))) + timedelta(seconds=verz)
        elif kind == "signal":
            verz, t_aus = dv + v, t + timedelta(seconds=dv + v)
        else:
            verz, t_aus = v, t + timedelta(seconds=v)
        mid = self.kurs(sym, d, t_aus)
        if mid is None:
            mid = ref
        sig = self.sigma_s(sym, d, t_aus, ref)
        px = mid * (1 + self._halbspread(d, t_aus) + self.p["schwankung_z"] * sig * math.sqrt(verz))
        if kind == "stop":
            px = max(px, ref)   # Kauf-Stop: nie unter dem Trigger, auch ohne Minuten-Treffer oder nach der Verzoegerung
        self.kauf_zeit[sym] = (d, t_aus)
        self._merke(sym, when, kind, "kauf", ref, px, verz)
        return px

    def verwerfen(self) -> None:
        """Der zuletzt berechnete Kauf kam nicht zustande (z. B. Preisgrenze): aus Protokoll und Kaufzeiten streichen."""
        if self.log and self.log[-1]["seite"] == "kauf":
            self.kauf_zeit.pop(self.log.pop()["sym"], None)

    # -- Verkauf ------------------------------------------------------------
    def sell(self, sym: str, when, kind: str, ref: float) -> float:
        d, t = self._zeit(when)
        oeff, _ = session_times(d)
        v = self.p["verzoegerung_s"]
        if kind == "limit":
            px, verz = ref, 0
        elif kind == "gap":
            px, verz = ref * (1 - self._halbspread(d, t or oeff)), 0
        elif kind == "stop":
            bis = t + timedelta(minutes=5) if t is not None else None
            ab = t or oeff
            kz = self.kauf_zeit.get(sym)
            if t is None and kz is not None and kz[0] == d:
                ab = max(ab, kz[1])   # am Einstiegstag erst ab dem tatsaechlichen Kauf suchen
            hit = self._erste_minute(sym, d, ab, bis, ref, oben=False)
            t_hit = hit[0] if hit else (t or oeff + timedelta(hours=1))     # ohne Minuten: mitten im Handel
            base = min(ref, float(hit[1])) if hit else ref     # Kerze eroeffnet schon unter dem Stop -> Eroeffnung
            sig = self.sigma_s(sym, d, t_hit if hit else t, ref)
            px = base * (1 - self._halbspread(d, t_hit) - self.p["stop_schwankung_z"] * sig * math.sqrt(v))
            verz = v
        else:   # 'open' oder 'market'
            t_aus = (t or oeff) + timedelta(seconds=v)
            mid = self.kurs(sym, d, t_aus)
            mid = ref if mid is None else mid
            sig = self.sigma_s(sym, d, t_aus, ref)
            px = mid * (1 - self._halbspread(d, t_aus) - self.p["schwankung_z"] * sig * math.sqrt(v))
            verz = v
        self._merke(sym, when, kind, "verkauf", ref, px, verz)
        return px

    def zusammenfassung(self) -> pd.DataFrame:
        """Mittlere Kosten in Basispunkten je Auftragsart (positiv = schlechter als der Referenzkurs)."""
        if not self.log:
            return pd.DataFrame()
        x = pd.DataFrame(self.log)
        return x.groupby(["seite", "art"]).kosten_bp.agg(["count", "mean", "median"]).round(1)
