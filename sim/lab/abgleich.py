"""Abgleich mit echten Kaeufen: Ausfuehrungsmodell aus dem Journal des Live-Bots einstellen.

Laeuft NUR auf Dilaras Mac, dort liegt data/journal.db mit echten Trades. Das Journal wird nur gelesen.
Aufruf:  python -m sim.lab abgleich [pfad/zu/journal.db]

Was ausgewertet wird (Spalten aus app/journal.py):
  - signal_price      Kurs (Yahoo) beim Kaufsignal      -> entry_price:  Aufschlag beim Kauf
  - exit_signal_price Kurs beim Ausstiegssignal          -> exit_price:   Abschlag beim Verkauf
  - data_age_min      Alter der Kursdaten beim Signal    -> Hinweis auf daten_verzoegerung_s
Ergebnis: Vorschlag fuer spread_bps / schwankung_z / daten_verzoegerung_s, NICHT automatisch uebernommen.
Ein Mensch traegt die Werte in sim/lab/ausfuehrung.json ein (mit Begruendung und Datum).
UNGEPRUEFT: noch nie gegen ein echtes Journal gelaufen (Stand 2026-12-15, im Journal seit 2026-10-16 kein Trade).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from sim.lab.ausfuehrung import lade_parameter

ROOT = Path(__file__).resolve().parents[2]


def auswerten(journal: Path | None = None) -> dict:
    p = Path(journal or ROOT / "data" / "journal.db")
    if not p.exists():
        raise SystemExit(f"Kein Journal unter {p}. Der Abgleich geht nur auf dem Rechner mit dem Live-Bot.")
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    cols = {r[1] for r in con.execute("PRAGMA table_info(trades)")}
    want = [c for c in ("entry_time", "entry_price", "signal_price", "exit_time", "exit_price", "exit_signal_price",
                        "data_age_min", "exit_reason", "status") if c in cols]
    t = pd.read_sql(f"SELECT {', '.join(want)} FROM trades", con)
    con.close()
    out: dict = dict(trades=len(t), parameter_jetzt=lade_parameter())
    if "signal_price" in t:
        e = t.dropna(subset=["signal_price", "entry_price"])
        e = e[e.signal_price > 0]
        bp = (e.entry_price / e.signal_price - 1) * 1e4
        out["kauf_aufschlag_bp"] = dict(n=int(len(bp)), mittel=round(float(bp.mean()), 1) if len(bp) else None,
                                        median=round(float(bp.median()), 1) if len(bp) else None)
    if "exit_signal_price" in t:
        x = t.dropna(subset=["exit_signal_price", "exit_price"])
        x = x[x.exit_signal_price > 0]
        bp = (1 - x.exit_price / x.exit_signal_price) * 1e4
        out["verkauf_abschlag_bp"] = dict(n=int(len(bp)), mittel=round(float(bp.mean()), 1) if len(bp) else None,
                                          median=round(float(bp.median()), 1) if len(bp) else None)
    if "data_age_min" in t and t.data_age_min.notna().any():
        out["datenalter_s_median"] = round(float(t.data_age_min.median() * 60), 0)
    # Vorschlag: gemessener Median-Aufschlag ersetzt Spread + Schwankung (grob, solange es wenige Trades sind)
    k = out.get("kauf_aufschlag_bp", {}).get("median")
    out["vorschlag"] = None if k is None else dict(
        spread_bps=max(1.0, round(2 * k * 0.5, 1)),
        daten_verzoegerung_s=out.get("datenalter_s_median"),
        hinweis="Nur mit mindestens 20 Trades uebernehmen. Halber Aufschlag als halbe Spanne, Rest als Schwankung.")
    return out
