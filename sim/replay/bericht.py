"""Ergebnisse eines Replay-Laufs: Trades, Kontoverlauf, Kennzahlen, Verstöße als Tabellen und kurzer Bericht.

Die Trades kommen vom nachgebauten Broker (das, was wirklich auf dem Konto passiert ist), nicht aus dem Journal
des Bots. Das Journal steht zum Vergleich daneben. Was nur für den ETF-Modus gilt, steht in bericht_etf.py.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

from sim.metrics import fmt, summarize
from sim.replay import bericht_etf

BERLIN = ZoneInfo("Europe/Berlin")


def zeit(ts: float | None) -> str:
    return dt.datetime.fromtimestamp(ts, BERLIN).strftime("%Y-%m-%d %H:%M:%S") if ts is not None else ""


# ---------------------------------------------------------------------------
def trades_liste(r) -> list[dict]:
    """Ein Eintrag je Position beim Broker, mit dem passenden Journal-Eintrag des Bots."""
    nach_order = {str(j["t212_entry_order_id"]): j for j in r.journal_zeilen() if j["t212_entry_order_id"]}
    b, out = r.broker, []
    for ep in b.episoden:
        j = next((nach_order[str(i)] for i in ep.order_ids(True) if str(i) in nach_order), None)
        menge, ein = ep.mittel(True)
        _, aus = ep.mittel(False)
        fx, satz = ep.fills[0].fx, b.gebuehr_von(ep.ticker)
        pnl, gebuehr, spanne, ende, offen = ep.pnl, ep.gebuehren, ep.spanne_kosten, ep.ende, ep.ende is None
        if offen:                                   # am Laufende noch offen: zum letzten Kurs bewertet
            p = b.pos[ep.ticker]
            kurs, fx_jetzt = b.geld(ep.ticker), b.fx(ep.ticker, r.uhr.jetzt)
            wert = p.menge * kurs / fx_jetzt
            pnl, gebuehr, aus, ende = pnl + wert * (1 - satz), gebuehr + wert * satz, kurs, r.uhr.jetzt
        stop = float(j["initial_stop_loss"]) if j else None
        risiko = (ein * (1 + satz) - stop * (1 - satz)) * menge / fx if stop and stop < ein else None
        f = ep.faktor
        out.append(dict(
            titel=ep.sym, ticker=ep.ticker, einstieg=zeit(ep.beginn), ausstieg=zeit(ende),
            kurs_ein=round(ein / f, 4), kurs_aus=round(aus * ep.split / f, 4), menge=round(menge * f, 6),
            stop=round(stop / f, 4) if stop else None,
            signal=round(j["signal_price"] / f, 4) if j and j["signal_price"] else None,
            grund=_grund(j, offen), pnl_eur=round(pnl, 4), r=round(pnl / risiko, 3) if risiko else 0.0,
            gebuehr_eur=round(gebuehr, 4), spanne_eur=round(spanne, 4),
            wert_eur=round(ein * menge / fx, 2), fx_ein=round(fx, 5), fx_aus=round(ep.fills[-1].fx, 5),
            journal_pnl=round(j["pnl_abs"], 4) if j and j["pnl_abs"] is not None else None,
            preisquelle=(j or {}).get("exit_price_source") or "", offen=offen, ts_ein=ep.beginn, ts_aus=ende))
    return out


def orders_liste(r) -> list[dict]:
    """Alle angenommenen Orders in der Reihenfolge, in der sie beim Broker ankamen."""
    return [dict(zeit=zeit(o.erstellt), ts=round(o.erstellt, 3), titel=o.ticker, art=o.art, menge=o.menge, limit=o.limit, stop=o.stop,
                 von=o.herkunft, status=o.status, kurs=round(o.schnitt, 4) or None, ende=zeit(o.beendet), nr=o.id)
            for o in r.broker.orders.values()]


def _grund(j, offen: bool) -> str:
    if offen:
        return "Laufende (Position noch offen)"
    if j is None:
        return "ohne Journal-Eintrag"
    return (j["exit_reason"] or "Journal noch offen").split(" | ")[0]


def auswerten(r) -> dict:
    trades = trades_liste(r)
    erg = dict(name=r.plan.name, von=r.plan.von, bis=r.plan.bis, kapital=r.plan.kapital, trades=trades, konto=r.konto, orders=orders_liste(r),
               kennzahlen=kennzahlen(trades, r.konto, r.plan.kapital), verstoesse=r.pruefer.ergebnis(),
               fingerabdruck=r.fingerabdruck(), meldungen=len(r.melder.liste),
               kill_aus=r.pruefer.kill_datum, stoerungen=r.stoerer.bilanz() if r.stoerer else None)
    if r.etf:
        erg["etf"] = bericht_etf.daten(r)
        erg["kennzahlen"] = bericht_etf.kennzahlen(r.konto, r.plan.kapital, erg["etf"])
    return erg


def kennzahlen(trades: list[dict], konto: list, kapital: float) -> dict:
    """Wie im Tages-Backtest (sim/metrics.py), damit beide Zahlen vergleichbar sind."""
    t = [dict(pnl_eur=x["pnl_eur"], r=x["r"], fees_eur=x["gebuehr_eur"], slippage_eur=x["spanne_eur"],
              exit_time=x["ausstieg"]) for x in trades]
    return summarize(t, konto, kapital)


def verkette(teile: list[dict]) -> dict:
    """Hängt Jahresläufe aneinander: Jedes Jahr startet mit dem Endstand des Vorjahres. Möglich, weil der Bot
    seine Positionsgröße immer in Prozent des Kontos rechnet."""
    stand = teile[0]["kapital"]
    trades, konto, verst, orders, faktoren = [], [], [], [], []
    for t in teile:
        f = stand / t["kapital"]
        faktoren.append(f)
        for x in t["trades"]:
            y = dict(x)
            for k in ("pnl_eur", "gebuehr_eur", "spanne_eur", "wert_eur", "journal_pnl"):
                if y[k] is not None:
                    y[k] = round(y[k] * f, 4)
            trades.append(y)
        konto += [(d, round(v * f, 4)) for d, v in t["konto"]]
        verst += [{**v, "lauf": t["name"]} for v in t["verstoesse"]]
        orders += t["orders"]
        stand = konto[-1][1] if konto else stand
    finger = hashlib.sha256("|".join(t["fingerabdruck"] for t in teile).encode()).hexdigest()[:16]
    erg = dict(name="verkettet", von=teile[0]["von"], bis=teile[-1]["bis"], kapital=teile[0]["kapital"], trades=trades,
               konto=konto, verstoesse=verst, orders=orders, fingerabdruck=finger,
               kennzahlen=kennzahlen(trades, konto, teile[0]["kapital"]),
               kill_aus=[x for t in teile for x in (t["kill_aus"] or [])])
    if teile[0].get("etf"):
        erg["etf"] = bericht_etf.verkette([t["etf"] for t in teile], faktoren)
        erg["kennzahlen"] = bericht_etf.kennzahlen(konto, erg["kapital"], erg["etf"])
    return erg


def jahrestabelle(konto: list, trades: list[dict], kapital: float) -> list[dict]:
    out, vorher = [], kapital
    for jahr in sorted({d[:4] for d, _ in konto}):
        werte = [v for d, v in konto if d[:4] == jahr]
        ts = [t for t in trades if t["ausstieg"][:4] == jahr]
        out.append(dict(jahr=jahr, rendite=round((werte[-1] / vorher - 1) * 100, 1), trades=len(ts),
                        gewinner=sum(t["pnl_eur"] > 0 for t in ts), pnl=round(sum(t["pnl_eur"] for t in ts), 2)))
        vorher = werte[-1]
    return out


# ---------------------------------------------------------------------------
# Dateien
# ---------------------------------------------------------------------------
def schreibe_csv(pfad: Path, zeilen: list[dict], felder: list[str] | None = None) -> None:
    """Tabelle mit Semikolon und Komma-Dezimalen, damit deutsches Excel sie direkt öffnet."""
    felder = felder or (list(zeilen[0]) if zeilen else [])
    with open(pfad, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(felder)
        for z in zeilen:
            w.writerow([str(z.get(k, "")).replace(".", ",") if isinstance(z.get(k), float) else
                        "" if z.get(k) is None else z.get(k) for k in felder])


def schreibe(ordner: Path, erg: dict, titel: str) -> Path:
    """Schreibt trades.csv, orders.csv, konto.csv, verstoesse.csv/.json, kennzahlen.json, ergebnis.json und bericht.md.
    Im ETF-Modus dazu umschichtungen.csv und tage.csv (Ziel und Anteil je Tag)."""
    ordner.mkdir(parents=True, exist_ok=True)
    schreibe_csv(ordner / "trades.csv", [{k: v for k, v in t.items() if not k.startswith("ts_")} for t in erg["trades"]])
    schreibe_csv(ordner / "orders.csv", [{k: v for k, v in o.items() if k != "ts"} for o in erg["orders"]])
    schreibe_csv(ordner / "konto.csv", [dict(datum=d, wert_eur=v) for d, v in erg["konto"]])
    if erg.get("etf"):
        schreibe_csv(ordner / "umschichtungen.csv", [{k: v for k, v in u.items() if k != "ts"} for u in erg["etf"]["umschichtungen"]])
        schreibe_csv(ordner / "tage.csv", erg["etf"]["tage"], ["datum", "ziel", "anteil", "kapital", "kurs", "zu_viel", "ausrede"])
    vs = erg["verstoesse"]
    schreibe_csv(ordner / "verstoesse.csv", vs, ["lauf", "schwere", "regel", "zeit", "titel", "dauer_min", "gemeldet", "text"])
    (ordner / "verstoesse.json").write_text(json.dumps(vs, ensure_ascii=False, indent=1), encoding="utf-8")
    kopf = {k: v for k, v in erg.items() if k not in ("trades", "konto", "verstoesse", "orders", "etf")}
    (ordner / "kennzahlen.json").write_text(json.dumps(kopf, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (ordner / "ergebnis.json").write_text(json.dumps(erg, ensure_ascii=False, default=float), encoding="utf-8")
    pfad = ordner / "bericht.md"
    pfad.write_text(bericht_text(erg, titel), encoding="utf-8")
    return pfad


def kennzahl_zeile(k: dict) -> str:
    if "umschichtungen" in k:
        return bericht_etf.kennzahl_zeile(k)
    return (f"{k['trades']} Trades, Treffer {fmt(k.get('winrate_pct'), 0, ' %')}, PF {fmt(k.get('pf'))}, "
            f"Ø {fmt(k.get('avg_r'))} R, Rendite {fmt(k.get('return_pct'), 1, ' %')}, größter Rücksetzer "
            f"{fmt(k.get('max_dd_pct'), 1, ' %')}")


def herkunft(erg: dict) -> str:
    """Welcher Bot-Code, welche Einstellungen, welche Annahmen: ohne das ist ein Ergebnis später nichts wert."""
    anders = ", ".join(f"{n} = {w}" for n, w in (erg.get("einstellungen") or {}).items())
    return (f"Bot-Code: {erg.get('code') or 'unbekannt'}. Abweichende Einstellungen: {anders or 'keine'}. "
            f"Annahmen: {erg.get('annahmen') or 'unbekannt'}. Gerechnet mit {erg.get('rechner') or 'unbekannt'}.")


def bericht_text(erg: dict, titel: str) -> str:
    k = erg["kennzahlen"]
    z = [f"# {titel}", "", f"Zeitraum {erg['von']} bis {erg['bis']}, Start {erg['kapital']:.0f} €. "
         f"Fingerabdruck `{erg['fingerabdruck']}` (gleicher Code = gleiche Orders).", herkunft(erg), "", f"**{kennzahl_zeile(k)}.**", ""]
    if erg.get("etf"):
        return "\n".join(z + bericht_etf.text(erg) + ["", "## Verstöße", ""] + verstoss_tabelle(erg["verstoesse"])) + "\n"
    z += ["| Jahr | Rendite | Trades | Gewinner |", "|---|---|---|---|"]
    z += [f"| {j['jahr']} | {fmt(j['rendite'], 1, ' %')} | {j['trades']} | {j['gewinner']} |"
          for j in jahrestabelle(erg["konto"], erg["trades"], erg["kapital"])]
    if erg.get("kill_aus"):
        z += ["", "Kill-Switch ausgelöst: " + ", ".join(erg["kill_aus"])]
    z += ["", "## Verstöße", ""] + verstoss_tabelle(erg["verstoesse"])
    z += ["", "## Ausstiege", "", "| Grund | Anzahl | Summe € |", "|---|---|---|"]
    gr = Counter(t["grund"].split("(")[0].split(":")[0].strip() for t in erg["trades"])
    for g, n in gr.most_common():
        s = sum(t["pnl_eur"] for t in erg["trades"] if t["grund"].startswith(g))
        z.append(f"| {g} | {n} | {fmt(s)} |")
    return "\n".join(z) + "\n"


def streuung_text(ergebnisse: list[dict], titel: str) -> str:
    """Derselbe Zeitraum mit verschiedenen Startwerten: So stark hängt das Ergebnis von den erzeugten Tagesverläufen ab."""
    felder = [("Trades", "trades", 0, ""), ("Treffer", "winrate_pct", 0, " %"), ("PF", "pf", 2, ""), ("Ø R", "avg_r", 2, ""),
              ("Rendite", "return_pct", 1, " %"), ("größter Rücksetzer", "max_dd_pct", 1, " %")]
    if ergebnisse[0].get("etf"):
        felder = bericht_etf.FELDER
    z = [f"# {titel}: {len(ergebnisse)} Startwerte", "", herkunft(ergebnisse[0]), "",
         "| Startwert | " + " | ".join(f[0] for f in felder) + " | schwere Verstöße | Fingerabdruck |", "|---" * (len(felder) + 3) + "|"]
    for e in ergebnisse:
        k = e["kennzahlen"]
        z.append(f"| {e['startwert']} | " + " | ".join(fmt(k.get(f), nd, einh) for _, f, nd, einh in felder)
                 + f" | {sum(v['schwere'] == 'hoch' for v in e['verstoesse'])} | `{e['fingerabdruck']}` |")
    for name, fn in (("Mittel", lambda x: sum(x) / len(x)), ("kleinster Wert", min), ("größter Wert", max)):
        spalten = [fmt(fn([e["kennzahlen"].get(f) or 0.0 for e in ergebnisse]), nd, einh) for _, f, nd, einh in felder]
        z.append(f"| **{name}** | " + " | ".join(spalten) + " | | |")
    return "\n".join(z) + "\n\nJeder Lauf einzeln: Unterordner `startwert_<Nummer>`.\n"


def verstoss_tabelle(vs: list[dict]) -> list[str]:
    if not vs:
        return ["Keine."]
    z = ["| Schwere | Regel | Anzahl | Beispiel |", "|---|---|---|---|"]
    ordnung = {"hoch": 0, "mittel": 1, "niedrig": 2}
    anzahl = Counter((v["schwere"], v["regel"]) for v in vs)
    for (schwere, regel), n in sorted(anzahl.items(), key=lambda x: (ordnung.get(x[0][0], 9), -x[1])):
        b = next(v for v in vs if v["regel"] == regel and v["schwere"] == schwere)
        z.append(f"| {schwere} | {regel} | {n} | {b['zeit']} {b['titel']}: {b['text']} |")
    return z


def ablauf_text(v: dict) -> str:
    """Ein Verstoß mit Vorgeschichte, lesbar für die Konsole."""
    z = [f"[{v['schwere']}] {v['regel']}  {v['zeit']}  {v['titel']}", f"  {v['text']}"]
    return "\n".join(z + [f"    {a}" for a in v["ablauf"]])
