"""Bericht für den ETF-Modus: Umschichtungen, Kontoverlauf und Kennzahlen statt einzelner Trades mit Stop und R.

Kennzahlen rechnet derselbe Code wie im ETF-Papierhandel (sim/etf_papier.py), damit beide Zahlen vergleichbar sind.
"""
from __future__ import annotations

from collections import Counter

import pandas as pd

from sim.etf_papier import kennzahlen as papier_kennzahlen
from sim.metrics import fmt

# Spalten der Streuungs-Tabelle (bericht.streuung_text): (Name, Feld, Nachkommastellen, Einheit)
FELDER = [("Umschichtungen", "umschichtungen", 0, ""), ("Rendite", "return_pct", 1, " %"), ("je Monat", "monat_pct", 2, " %"),
          ("größter Rücksetzer", "max_dd_pct", 1, " %"), ("im Mittel investiert", "investiert_pct", 0, " %")]
LIMIT_TITEL = "Daily-Drawdown-Limit erreicht"


def daten(r) -> dict:
    """Was ein ETF-Lauf zusätzlich liefert. r: der fertige Replay."""
    P, kurs = r.pruefer, r.kurse.kurs(r.pruefer.sym, r.uhr.jetzt)
    journal = sum((j["pnl_abs"] or 0.0) if j["status"] == "closed" else (kurs - j["entry_price"]) * j["quantity"]
                  for j in r.journal_zeilen() if j["ticker"] == P.tk)
    titel = [(r.protokoll.uhr_text(ts)[:10], t.removeprefix("Trading212-Bot: ")) for ts, t, _ in r.melder.liste]
    return dict(einsatz=P.einsatz, taktik=str(r.einstellungen.get("etf_taktik")), umschichtungen=P.umschichtungen, tage=P.tage,
                luecken=r.luecken, journal_eur=round(journal, 4), konto_eur=round(r.broker.eigenkapital(mitte=True) - r.plan.kapital, 4),
                limit_tage=[d for d, t in titel if t == LIMIT_TITEL], meldungen=dict(Counter(t for _, t in titel)))


def verkette(teile: list[dict], faktoren: list[float]) -> dict:
    """Hängt Teilläufe aneinander. faktoren: so viel größer ist das Konto zu Beginn jedes Teils als dessen Startkapital."""
    um = [{**u, "kapital": u["kapital"] * f, "stueck": u["stueck"] * f} for t, f in zip(teile, faktoren) for u in t["umschichtungen"]]
    tage = [{**x, "kapital": round(x["kapital"] * f, 4)} for t, f in zip(teile, faktoren) for x in t["tage"]]
    return dict(einsatz=teile[0]["einsatz"], taktik=teile[0]["taktik"], umschichtungen=um, tage=tage, luecken=[d for t in teile for d in t["luecken"]],
                journal_eur=sum(t["journal_eur"] * f for t, f in zip(teile, faktoren)),
                konto_eur=sum(t["konto_eur"] * f for t, f in zip(teile, faktoren)), limit_tage=[d for t in teile for d in t["limit_tage"]],
                meldungen=dict(sum((Counter(t["meldungen"]) for t in teile), Counter())))


def kennzahlen(konto: list, kapital: float, etf: dict) -> dict:
    """Rendite, Monatsschnitt und Rücksetzer aus den Kontoständen zu jedem Xetra-Schluss."""
    k, um = papier_kennzahlen(konto, kapital), etf["umschichtungen"]
    anteile = [x["anteil"] for x in etf["tage"]]
    return dict(umschichtungen=len(um), kaeufe=sum(u["art"] == "KAUF" for u in um), verkaeufe=sum(u["art"] != "KAUF" for u in um),
                return_pct=k["rendite_pct"], monat_pct=k["monat_pct"], max_dd_pct=k["max_dd_pct"], calmar=k["calmar"],
                investiert_pct=100 * sum(anteile) / len(anteile) if anteile else 0.0)


def kennzahl_zeile(k: dict) -> str:
    return (f"Rendite {fmt(k['return_pct'], 1, ' %')} ({fmt(k['monat_pct'], 2, ' %')} je Monat), größter Rücksetzer {fmt(k['max_dd_pct'], 1, ' %')}, "
            f"{k['umschichtungen']} Umschichtungen ({k['kaeufe']} Käufe), im Mittel {fmt(k['investiert_pct'], 0, ' %')} investiert")


def jahre(konto: list, kapital: float) -> dict[str, dict]:
    """Je Jahr: Rendite und tiefster Stand unter dem bisherigen Hoch, in Prozent."""
    s = pd.Series([float(v) for _, v in konto], index=[d[:4] for d, _ in konto])
    tief, out, vorher = (s / s.cummax().clip(lower=kapital) - 1) * 100, {}, float(kapital)
    for jahr in dict.fromkeys(s.index):
        ende = float(s[s.index == jahr].iloc[-1])
        out[jahr] = dict(rendite=(ende / vorher - 1) * 100, max_dd=float(tief[tief.index == jahr].min()))
        vorher = ende
    return out


def text(erg: dict) -> list[str]:
    """Mittelteil des Berichts: Jahre, Lücken, Journal, Meldungen."""
    e = erg["etf"]
    z = ["| Jahr | Rendite | tiefster Stand unter dem Hoch | Umschichtungen | im Mittel investiert |", "|---|---|---|---|---|"]
    for jahr, j in jahre(erg["konto"], erg["kapital"]).items():
        anteile = [x["anteil"] for x in e["tage"] if x["datum"][:4] == jahr]
        z.append(f"| {jahr} | {fmt(j['rendite'], 1, ' %')} | {fmt(j['max_dd'], 1, ' %')} | {sum(u['tag'][:4] == jahr for u in e['umschichtungen'])} | "
                 f"{fmt(100 * sum(anteile) / max(len(anteile), 1), 0, ' %')} |")
    if erg.get("kill_aus"):
        z += ["", "Kill-Switch ausgelöst: " + ", ".join(erg["kill_aus"])]
    if e["limit_tage"]:
        z += ["", f"Tageslimit erreicht an {len(e['limit_tage'])} Tagen: {', '.join(e['limit_tage'])}"]
    if e["luecken"]:
        z += ["", f"Tage ohne Kerze des ETF im Archiv, der Bot schläft dort ({len(e['luecken'])}): {', '.join(e['luecken'])}"]
    z += ["", f"Gewinn laut Journal des Bots {fmt(e['journal_eur'])} €, laut Konto {fmt(e['konto_eur'])} €. Bewertet zum Mittelkurs am Ende.", "",
          "Meldungen des Bots: " + (", ".join(f"{t} ({n})" for t, n in sorted(e["meldungen"].items(), key=lambda x: -x[1])) or "keine")]
    return z
