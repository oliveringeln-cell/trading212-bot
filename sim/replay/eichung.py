"""Eichung: Taugen die erzeugten Tagesverläufe? Zwei Proben an Tagen, für die es echte feine Kerzen gibt.

1. Form: echte 5-Minuten-Tage gegen erzeugte Verläufe mit derselben Tageskerze (Länge des Wegs, Lage von Hoch und Tief,
   Rücksetzer).
2. Kaufkurs: Was zahlt der Bot an einem Signaltag, was der Tages-Backtest? Einmal auf echten Stundenkerzen, einmal auf
   erzeugten Verläufen derselben Tage. Ist der Unterschied gleich groß, kommt er vom Bot und nicht von der Erzeugung.
"""
from __future__ import annotations

import datetime as dt
import json
import zlib
from types import SimpleNamespace
from typing import Optional

import numpy as np
import pandas as pd

from sim.metrics import fmt
from sim.replay import umgebung
from sim.replay.kurse import Kurse, erzeuge_verlauf, lese_fein, oeffne_archiv
from sim.replay.uhr import Uhr
from sim.replay.vergleich import tages_backtest

MASSE = ("Länge des Wegs geteilt durch die Tagesspanne", "Spanne einer 5-Minuten-Kerze geteilt durch die Tagesspanne",
         "Lage des Hochs (0 = Eröffnung, 1 = Schluss)", "Lage des Tiefs", "größter Rücksetzer geteilt durch die Tagesspanne",
         "mittlerer Abstand zum bisherigen Hoch", "Anteil des Wegs in den ersten 65 Minuten", "Anteil des Wegs in den letzten 65 Minuten",
         "Tief kommt vor dem Hoch")


def form(k: np.ndarray) -> list[float]:
    """Misst die Form eines Tages aus seinen Kerzen (open, high, low, close), siehe MASSE."""
    o, h, l, c = k[:, 0], k[:, 1], k[:, 2], k[:, 3]
    spanne, n, sechstel = h.max() - l.min(), len(k), len(k) // 6
    weg = np.abs(np.diff(np.concatenate([[o[0]], c])))
    hoch = np.maximum.accumulate(h)
    ih, il = int(h.argmax()), int(l.argmin())
    return [weg.sum() / spanne, (h - l).mean() / spanne, ih / (n - 1), il / (n - 1), (hoch - l).max() / spanne,
            (hoch - c).mean() / spanne, weg[:sechstel].sum() / weg.sum(), weg[-sechstel:].sum() / weg.sum(), float(il < ih)]


def probe_form(symbole: list[str], db: Optional[str]) -> list[str]:
    con = oeffne_archiv(db)
    try:
        fein = lese_fein(con, symbole, "5m", dt.date(2026, 1, 1), dt.date(2099, 1, 1))
    finally:
        con.close()
    echt, erzeugt, steigt, daten = [], [], [], []
    for s, tage in fein.items():
        for tag, z in tage.items():
            k = z[:, 1:5]
            o, h, l, c = k[0, 0], k[:, 1].max(), k[:, 2].min(), k[-1, 3]
            if len(k) != 78 or h <= l:
                continue
            proben = []
            for j in range(3):
                p = erzeuge_verlauf(o, h, l, c, 78, np.random.default_rng(zlib.crc32(f"{j}|{s}|{tag}".encode())))
                proben.append(form(np.stack([p[:, 0], p.max(axis=1), p.min(axis=1), p[:, 3]], axis=1)))
            echt.append(form(k)), erzeugt.append(np.mean(proben, axis=0)), steigt.append(c >= o), daten.append(tag)
    if not echt:
        return ["## 1. Form der Tage", "", "Keine vollständigen Tage mit 5-Minuten-Kerzen im Archiv."]
    e, g, auf = np.array(echt), np.array(erzeugt), np.array(steigt)
    z = ["## 1. Form der Tage", "", f"{len(e)} echte Titel-Tage mit 5-Minuten-Kerzen, {dt.date.fromordinal(min(daten))} bis "
         f"{dt.date.fromordinal(max(daten))}. Mittelwerte:", "", "| Maß | echt | erzeugt |", "|---|---|---|"]
    z += [f"| {name} | {fmt(e[:, i].mean(), 3)} | {fmt(g[:, i].mean(), 3)} |" for i, name in enumerate(MASSE[:-1])]
    z += [f"| {MASSE[-1]}, {text} Tage | {fmt(e[m, -1].mean(), 3)} | {fmt(g[m, -1].mean(), 3)} |"
          for text, m in (("steigende", auf), ("fallende", ~auf))]
    return z


def probe_kaufkurs(symbole: list[str], settings: dict, von: str, bis: str, db: Optional[str], proben: int = 5) -> list[str]:
    a, b = dt.date.fromisoformat(von), dt.date.fromisoformat(bis)
    taktik, ind, _ = tages_backtest(settings, symbole, von, bis, db)
    mehr = dict(db=db, preise_strecken=False)
    echt = Kurse.aus_archiv(Uhr(0), symbole, a, b, **mehr)
    erzeugt = [Kurse.aus_archiv(Uhr(0), symbole, a, b, fein=False, startwert=i, **mehr) for i in range(proben)]
    K, warten, ende = echt.kalender, 60 * float(settings["swing_entry_delay_min"]), 60 * float(settings["swing_entry_end_before_close_min"])

    def kurs_bot(kurse: Kurse, sym: str, tag: int, o) -> float:
        """Kurs beim ersten Durchlauf im Einstiegsfenster, bei dem der Bot kaufen würde (nan: gar nicht)."""
        p = np.array([kurse.kurs(sym, t) for t in np.arange(K.auf[tag] + warten, K.zu[tag] - ende, 60.0)])
        ok = (p >= o.trigger) & (p <= o.max_entry)
        return float(p[ok][0]) if ok.any() else float("nan")
    signale, zeilen = 0, []
    for i, tag in enumerate(K.tage):
        if not a.toordinal() <= tag <= b.toordinal():
            continue
        for o in taktik.signals(pd.Timestamp(dt.date.fromordinal(K.tage[i - 1])), ind, SimpleNamespace(last_exit={})):
            T = echt.titel[o.sym]
            if tag not in T.tage:
                continue
            k = T.tage.index(tag)
            if echt.verlauf(o.sym, k).echt == "erzeugt":
                continue                                      # kein Tag mit echten feinen Kerzen
            signale += 1
            auf, hoch, _, schluss = (float(x) for x in T.werte[k, :4])
            if hoch >= o.trigger and auf <= o.max_entry:      # hier kauft der Tages-Backtest
                ein = max(auf, o.trigger)
                zeilen.append([ein, schluss, ein - o.stop, kurs_bot(echt, o.sym, tag, o)] + [kurs_bot(g, o.sym, tag, o) for g in erzeugt])
    if not zeilen:
        return ["## 2. Kaufkurs", "", f"Keine Käufe an Tagen mit echten feinen Kerzen, {von} bis {bis}."]
    w = np.array(zeilen)
    ein, schluss, risiko, bot, gen = w[:, 0:1], w[:, 1:2], w[:, 2:3], w[:, 3:4], w[:, 4:]

    def mittel(x: np.ndarray) -> tuple[float, float]:
        x = x[~np.isnan(x)]
        return float(x.mean()), float(x.std() / len(x) ** 0.5)
    (pe, fe), (pg, _) = mittel(100 * (bot / ein - 1)), mittel(100 * (gen / ein - 1))
    (rb, _), (re, _), (rg, _) = mittel((schluss - ein) / risiko), mittel((schluss - bot) / risiko), mittel((schluss - gen) / risiko)
    verpasst = np.isnan(bot[:, 0])
    rv = mittel(((schluss - ein) / risiko)[verpasst])[0] if verpasst.any() else None
    return ["## 2. Kaufkurs", "", f"{signale} Kaufsignale an Tagen mit echten Stunden- oder 5-Minuten-Kerzen, {von} bis {bis}. "
            f"Der Tages-Backtest kauft davon {len(w)}. „Erzeugt“ ist das Mittel aus {proben} Startwerten.", "",
            "| | echte Kerzen | erzeugt |", "|---|---|---|",
            f"| davon kauft auch der Bot | {int((~verpasst).sum())} | {fmt(float((~np.isnan(gen)).sum() / proben), 0)} |",
            f"| Bot zahlt mehr als der Backtest | {fmt(pe, 2, ' %')} (± {fmt(fe, 2)}) | {fmt(pg, 2, ' %')} |",
            f"| Ergebnis bis Tagesschluss, Bot | {fmt(re, 2)} R | {fmt(rg, 2)} R |",
            f"| Ergebnis bis Tagesschluss, Backtest | {fmt(rb, 2)} R | |",
            f"| Käufe, die nur der Backtest hat: Ergebnis bis Tagesschluss | {fmt(rv, 2)} R | |"]


def pruefe(von: str, bis: str, db: Optional[str], app: Optional[str]) -> str:
    m = umgebung.lade_app(app)
    wl = json.loads((m.ordner / "watchlist.json").read_text(encoding="utf-8"))
    symbole = [e["yf_symbol"] for e in wl if e.get("market", "US") == "US"]
    return "\n".join(["# Eichung der erzeugten Tagesverläufe", ""] + probe_form(symbole, db) + [""]
                     + probe_kaufkurs(symbole, m.config.load_shared_settings(), von, bis, db)) + "\n"
