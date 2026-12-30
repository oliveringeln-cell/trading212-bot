"""Vergleich: dieselbe Taktik im Replay (echter Bot, Minute für Minute) und im Tages-Backtest (sim/engine.py).

Beide bekommen dieselben Kurse aus dem Archiv. Jeder Trade wird zugeordnet, und zu jedem Unterschied steht der Grund
dabei. Weil höchstens eine Position offen sein darf, zieht eine einzige Abweichung oft weitere nach sich („Folge“).
"""
from __future__ import annotations

import datetime as dt
import json
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import numpy as np
import pandas as pd

from sim.backtest import run_daily
from sim.engine import START_CAPITAL
from sim.metrics import fmt, summarize
from sim.replay import bericht, umgebung
from sim.replay.kurse import INDEX, Kurse, lese_tage, oeffne_archiv
from sim.replay.uhr import Uhr
from sim.tactics import SwingPullback


def tages_backtest(settings: dict, symbole: list[str], von: str, bis: str, db: Optional[str]):
    """Der vorhandene Tages-Backtest mit SwingPullback auf den Archivkursen."""
    con = oeffne_archiv(db)
    try:
        roh = lese_tage(con, symbole + [INDEX], dt.date(2015, 6, 1), dt.date.fromisoformat(bis))
    finally:
        con.close()
    daten = {s: pd.DataFrame(a[:, 1:6], columns=["open", "high", "low", "close", "volume"],
                             index=pd.DatetimeIndex([dt.date.fromordinal(int(x)) for x in a[:, 0]])) for s, a in roh.items()}
    idx = daten.pop(INDEX)
    taktik = SwingPullback(settings)
    konto = run_daily(taktik, daten, idx, von)
    return taktik, taktik.prepare(daten, idx), konto


class Vergleich:
    def __init__(self, erg: dict, db: Optional[str], app: Optional[str]):
        m = umgebung.lade_app(app)
        self.s = m.config.load_shared_settings()
        wl = json.loads((m.ordner / "watchlist.json").read_text(encoding="utf-8"))
        symbole = [e["yf_symbol"] for e in wl if e.get("market", "US") == "US"]
        self.erg = erg
        self.taktik, self.ind, self.konto = tages_backtest(self.s, symbole, erg["von"], erg["bis"], db)
        self.kurse = Kurse.aus_archiv(Uhr(0), symbole, dt.date.fromisoformat(erg["von"]), dt.date.fromisoformat(erg["bis"]), db,
                                      preise_strecken=False)
        self.K = self.kurse.kalender
        self.bot = [dict(t, tag=dt.datetime.fromtimestamp(t["ts_ein"], bericht.BERLIN).date().toordinal()) for t in erg["trades"]]
        self.alt = [dict(t, tag=dt.date.fromisoformat(t["entry_time"]).toordinal(),
                         ende=dt.date.fromisoformat(t["exit_time"]).toordinal()) for t in self.konto.trades]
        self._signale: dict[int, dict] = {}

    # -- Hilfen ------------------------------------------------------------
    def signale(self, tag: int) -> dict:
        """Kaufaufträge des Backtests für diesen Handelstag (Signal vom Vortag), ohne Sperren."""
        if tag not in self._signale:
            i = self.K.stelle[tag] - 1
            d = pd.Timestamp(dt.date.fromordinal(self.K.tage[i]))
            self._signale[tag] = {o.sym: o for o in self.taktik.signals(d, self.ind, SimpleNamespace(last_exit={}))}
        return self._signale[tag]

    def fenster(self, tag: int) -> tuple[float, float]:
        return (self.K.auf[tag] + 60 * float(self.s["swing_entry_delay_min"]),
                self.K.zu[tag] - 60 * float(self.s["swing_entry_end_before_close_min"]))

    def kaufbar(self, sym: str, tag: int, o) -> tuple[Optional[float], str]:
        """(erster Zeitpunkt im Einstiegsfenster, zu dem der Bot kaufen würde; sonst der Grund, warum nicht)."""
        a, b = self.fenster(tag)
        zeiten = np.arange(self.K.auf[tag], self.K.zu[tag], 60.0)
        kurs = np.array([self.kurse.kurs(sym, t) for t in zeiten])
        ok = (kurs >= o.trigger) & (kurs <= o.max_entry)
        drin = (zeiten >= a) & (zeiten <= b)
        if (ok & drin).any():
            return float(zeiten[ok & drin][0]), ""
        ueber = kurs >= o.trigger
        if (ueber & drin).any():
            return None, "Kurs im Einstiegsfenster schon mehr als 1 ATR über dem Trigger"
        if (ueber & (zeiten < a)).any():
            return None, "Ausbruch nur in den ersten 30 Minuten, der Bot wartet da noch"
        if (ueber & (zeiten > b)).any():
            return None, "Ausbruch erst in den letzten 30 Minuten, der Bot kauft da nicht mehr"
        return None, "Trigger nur für Sekunden berührt"

    # -- Zuordnen ------------------------------------------------------------
    def zuordnen(self) -> None:
        frei = list(self.bot)
        self.paare, self.nur_alt = [], []
        for e in self.alt:
            nah = [b for b in frei if b["titel"] == e["sym"] and abs(self.K.stelle[b["tag"]] - self.K.stelle[e["tag"]]) <= 1]
            if nah:
                b = min(nah, key=lambda x: abs(x["tag"] - e["tag"]))
                frei.remove(b)
                self.paare.append((e, b))
            else:
                self.nur_alt.append(e)
        self.nur_bot = frei

    def grund_nur_backtest(self, e: dict) -> str:
        o = self.signale(e["tag"]).get(e["sym"])
        a, b = self.fenster(e["tag"])
        if o is None:
            return "Signal nicht nachvollziehbar"
        ab, warum = self.kaufbar(e["sym"], e["tag"], o)
        if ab is None:
            return warum
        halter = [x for x in self.bot if x["ts_ein"] < ab and x["ts_aus"] > ab]
        if halter:
            x = halter[0]
            return "Bot kaufte am selben Tag vorher einen anderen Titel" if x["tag"] == e["tag"] else "Folge: Bot hielt noch einen anderen Titel"
        letzte = [x["ts_aus"] for x in self.bot if x["titel"] == e["sym"] and x["ts_aus"] < ab]
        if letzte and ab - max(letzte) < 86_400 * float(self.s["swing_reentry_cooldown_days"]):
            return "Sperre von 3 Tagen nach dem letzten Verkauf"
        if any(a <= x["ts_ein"] <= b for x in self.bot):
            return "Bot kaufte am selben Tag einen anderen Titel"
        return "Limit nicht erreicht oder Gebühren-Filter"

    def grund_nur_bot(self, b: dict) -> str:
        tag, sym = b["tag"], b["titel"]
        halter = next((e for e in self.alt if e["tag"] < tag <= e["ende"]), None)
        if halter is not None:
            return ("Backtest verkaufte an dem Tag erst und kauft frühestens am nächsten" if halter["ende"] == tag
                    else "Folge: Backtest hielt noch einen anderen Titel")
        anderer = next((e for e in self.alt if e["tag"] == tag), None)
        if anderer is not None:
            return "Backtest nahm einen anderen Titel (höherer Rang), beim Bot zählt, was zuerst auslöst"
        o = self.signale(tag).get(sym)
        if o is None:
            return "kein Signal im Backtest"
        k = self.kurse.titel[sym].tage.index(tag)
        if self.kurse.titel[sym].werte[k, 0] > o.max_entry:
            return "Eröffnung zu hoch für den Backtest, Kurs kam später zurück"
        letzte = [e["ende"] for e in self.alt if e["sym"] == sym and e["ende"] <= tag]
        if letzte and tag - max(letzte) <= int(self.s["swing_reentry_cooldown_days"]) + 1:
            return "Sperre im Backtest nach dem letzten Verkauf"
        return "sonstiges"

    @staticmethod
    def art_ausstieg(text: str) -> str:
        for wort, art in (("Trend", "Trend"), ("Swing-Exit", "Trend"), ("Take-Profit", "Ziel"), ("Ziel", "Ziel"), ("Laufende", "offen"),
                          ("Stop", "Stop"), ("Abgleich", "Stop")):
            if wort in text:
                return art
        return text[:20]

    def zerlege(self, e: dict, b: dict) -> dict:
        """Woher kommt der Unterschied? In Prozent des Einsatzes, Summe der Teile = ganzer Unterschied."""
        ein, aus = b["kurs_ein"] / e["entry"] - 1, b["kurs_aus"] / e["exit"] - 1
        brutto_e, brutto_b = e["exit"] / e["entry"], b["kurs_aus"] / b["kurs_ein"]
        ret_e = e["pnl_eur"] / (e["qty"] * e["entry"])
        ret_b = b["pnl_eur"] / b["wert_eur"]
        waehrung = brutto_b * (b["fx_ein"] / b["fx_aus"] - 1)
        einstieg = e["exit"] / b["kurs_ein"] - brutto_e
        ausstieg = brutto_b - e["exit"] / b["kurs_ein"]
        kosten = ret_b - ret_e - waehrung - einstieg - ausstieg
        ae, ab = self.art_ausstieg(e["why"]), self.art_ausstieg(b["grund"])
        tage = self._handelstage(e["ende"], dt.datetime.fromtimestamp(b["ts_aus"], bericht.BERLIN).date().toordinal())
        if ab == "offen":
            warum = "Lauf endet, Position noch offen"
        elif tage == 0 and ae == ab:
            warum = "gleicher Ausstieg"
        elif tage < 0 and ab == "Stop":
            warum = "Bot früher ausgestoppt (Stop wird im Tagesverlauf nachgezogen)"
        elif tage == 0 and ab == "Stop":
            warum = "Bot am selben Tag ausgestoppt"
        elif tage == 0 and ab == "Trend":
            warum = "Backtest am selben Tag ausgestoppt"
        else:
            warum = f"Bot {'früher' if tage < 0 else 'später'} verkauft ({ab} statt {ae})"
        return dict(einstieg_pct=100 * einstieg, ausstieg_pct=100 * ausstieg, waehrung_pct=100 * waehrung, kosten_pct=100 * kosten,
                    gesamt_pct=100 * (ret_b - ret_e), ein_diff_pct=100 * ein, aus_diff_pct=100 * aus, tage=tage, warum=warum)

    def _handelstage(self, a: int, b: int) -> int:
        return bisect_right(self.K.tage, b) - bisect_right(self.K.tage, a)


def vergleiche(erg: dict, ordner: Path, db: Optional[str] = None, app: Optional[str] = None) -> str:
    v = Vergleich(erg, db, app)
    v.zuordnen()
    zeilen, teile = [], []
    for e, b in v.paare:
        z = v.zerlege(e, b)
        teile.append(z)
        zeilen.append(dict(art="beide", titel=e["sym"], tag=e["entry_time"], backtest_ein=e["entry"], bot_ein=b["kurs_ein"],
                           backtest_aus_am=e["exit_time"], bot_aus_am=b["ausstieg"][:10], backtest_aus=e["exit"],
                           bot_aus=b["kurs_aus"], backtest_r=e["r"], bot_r=b["r"], backtest_eur=e["pnl_eur"], bot_eur=b["pnl_eur"],
                           grund=z["warum"], **{k: round(z[k], 3) for k in ("einstieg_pct", "ausstieg_pct", "waehrung_pct", "kosten_pct", "gesamt_pct")}))
    for e in v.nur_alt:
        zeilen.append(dict(art="nur Backtest", titel=e["sym"], tag=e["entry_time"], backtest_ein=e["entry"], backtest_aus_am=e["exit_time"],
                           backtest_aus=e["exit"], backtest_r=e["r"], backtest_eur=e["pnl_eur"], grund=v.grund_nur_backtest(e)))
    for b in v.nur_bot:
        zeilen.append(dict(art="nur Bot", titel=b["titel"], tag=b["einstieg"][:10], bot_ein=b["kurs_ein"], bot_aus_am=b["ausstieg"][:10],
                           bot_aus=b["kurs_aus"], bot_r=b["r"], bot_eur=b["pnl_eur"], grund=v.grund_nur_bot(b)))
    zeilen.sort(key=lambda z: (z["tag"], z["art"]))
    felder = ["art", "titel", "tag", "grund", "backtest_r", "bot_r", "backtest_eur", "bot_eur", "backtest_ein", "bot_ein", "backtest_aus_am",
              "bot_aus_am", "backtest_aus", "bot_aus", "einstieg_pct", "ausstieg_pct", "waehrung_pct", "kosten_pct", "gesamt_pct"]
    bericht.schreibe_csv(ordner / "vergleich.csv", zeilen, felder)
    text = _text(v, erg, zeilen, teile)
    (ordner / "vergleich.md").write_text(text, encoding="utf-8")
    return text


def _text(v: Vergleich, erg: dict, zeilen: list[dict], teile: list[dict]) -> str:
    s = summarize(v.konto.trades, v.konto.equity, START_CAPITAL)
    summe = lambda art, feld: sum(z.get(feld) or 0 for z in zeilen if z["art"] == art)      # noqa: E731
    z = [f"# Replay gegen Tages-Backtest, {erg['von']} bis {erg['bis']}", "", "| | Tages-Backtest | Replay (echter Bot) |", "|---|---|---|"]
    k = erg["kennzahlen"]
    for name, feld, nd, einheit in (("Trades", "trades", 0, ""), ("Treffer", "winrate_pct", 0, " %"), ("PF", "pf", 2, ""),
                                    ("Ø R", "avg_r", 2, ""), ("Summe R", "sum_r", 1, ""), ("Rendite", "return_pct", 1, " %"),
                                    ("größter Rücksetzer", "max_dd_pct", 1, " %")):
        z.append(f"| {name} | {fmt(s.get(feld), nd, einheit)} | {fmt(k.get(feld), nd, einheit)} |")
    z += ["", "## Welche Trades gibt es nur auf einer Seite?", "",
          "| | Anzahl | Summe R Backtest | Summe R Bot |", "|---|---|---|---|",
          f"| in beiden | {len(v.paare)} | {fmt(summe('beide', 'backtest_r'), 1)} | {fmt(summe('beide', 'bot_r'), 1)} |",
          f"| nur Backtest | {len(v.nur_alt)} | {fmt(summe('nur Backtest', 'backtest_r'), 1)} | – |",
          f"| nur Bot | {len(v.nur_bot)} | – | {fmt(summe('nur Bot', 'bot_r'), 1)} |"]
    for art, feld in (("nur Backtest", "backtest_r"), ("nur Bot", "bot_r")):
        z += ["", f"**{art}, Gründe:**", "", "| Grund | Anzahl | Summe R |", "|---|---|---|"]
        gr = defaultdict(list)
        for x in zeilen:
            if x["art"] == art:
                gr[x["grund"]].append(x[feld])
        z += [f"| {g} | {len(r)} | {fmt(sum(r), 1)} |" for g, r in sorted(gr.items(), key=lambda t: -len(t[1]))]
    if teile:
        mittel = {f: float(np.mean([t[f] for t in teile])) for f in ("gesamt_pct", "einstieg_pct", "ausstieg_pct", "waehrung_pct", "kosten_pct")}
        z += ["", f"## Dieselben Trades im Detail ({len(teile)})", "",
              "Mittlerer Unterschied je Trade in Prozent des Einsatzes (minus = der Bot steht schlechter da):", "",
              "| Teil | je Trade |", "|---|---|",
              f"| Kaufkurs (Bot wartet 30 Minuten, dann Limit), samt Spanne und Rutscher | {fmt(mittel['einstieg_pct'], 2, ' %')} |",
              f"| Ausstieg (Zeitpunkt und Kurs), samt Spanne und Rutscher | {fmt(mittel['ausstieg_pct'], 2, ' %')} |",
              f"| Währung EUR/USD während der Haltezeit | {fmt(mittel['waehrung_pct'], 2, ' %')} |",
              f"| Gebühren (im Backtest steckt hier zusätzlich ein pauschaler Rutscher von 0,10 % je Richtung) | {fmt(mittel['kosten_pct'], 2, ' %')} |",
              f"| **zusammen** | **{fmt(mittel['gesamt_pct'], 2, ' %')}** |", "",
              "| Ausstieg | Anzahl | Summe R Backtest | Summe R Bot |", "|---|---|---|---|"]
        gr = defaultdict(lambda: [0, 0.0, 0.0])
        for (e, b), t in zip(v.paare, teile):
            g = gr[t["warum"]]
            g[0], g[1], g[2] = g[0] + 1, g[1] + e["r"], g[2] + b["r"]
        z += [f"| {w} | {n} | {fmt(re, 1)} | {fmt(rb, 1)} |" for w, (n, re, rb) in sorted(gr.items(), key=lambda t: -t[1][0])]
    z += ["", "Jeder einzelne Trade mit Grund steht in `vergleich.csv`."]
    return "\n".join(z) + "\n"
