"""Alle Tabellen zu Suche 10 als Markdown: python -m sim.suche.runde10 text

Sie stehen so im Bericht (taktik-suche-10.md), die letzten zwei (Gruppen, Effekte aus den Aufsätzen) dort nur als Sätze.
Liest nur die gespeicherten Ergebnisse aus data/suche/kalender_auf_a/ und rechnet nichts neu.
"""
from __future__ import annotations

from sim.suche import protokoll
from sim.suche.runde10 import FAMILIE, GRUPPEN, P, VARIANTEN, name
from sim.suche.runde6_text import mdc, tabelle, z

ETF, LANG = "ETF 2013–2020", "Nasdaq in Euro 1972–2020"
WER = {"Kandidat": "**Kandidat:** Mai bis Oktober nichts halten, außer am Monatswechsel", "Sommer": "bis 2012 beste Sommerbremse: Mai bis Oktober A mal 0,75",
       "Monatswechsel": "bis 2012 bester Monatswechsel: an diesen vier Tagen A, sonst A mal 0,5", "A": "**A unverändert**", "Halten": "Nasdaq halten"}
MUSTER = {"Mai bis Oktober": "Mai bis Oktober", "letzte 1 plus erste 3": "letzter und erste drei Handelstage des Monats", "letzte 4 plus erste 3": "letzte vier und erste drei",
          "vor US-Feiertag": "Tag vor US-Feiertag", "Fed-Tag und Tag davor": "Fed-Tag und Tag davor (ab 1994)", "zweites Amtsjahr, April bis September": "zweites Amtsjahr, April bis September"}
MAERKTE = {"US-Gesamtmarkt": "US gesamt", "sp500": "S&P 500", "nasdaq": "Nasdaq", "dax": "DAX", "ftse": "FTSE", "cac": "CAC", "smi": "SMI", "aex": "AEX", "nikkei": "Nikkei", "hsi": "Hang Seng"}
# Erfundene Kalender mit der Wirkung aus den Aufsätzen: Schritt in eichen.json -> Name
AUFSATZ = {"halbjahr 55": "Sommer (Zhang/Jacobsen)", "fenster 69": "Monatswechsel (McConnell/Xu)", "tage 75": "US-Feiertag (Ariel)", "fed 70": "Fed-Tage (Lucca/Moench)",
           "wahl 80": "Wahlzyklus (wie oft berichtet)"}


def proz(x) -> str:
    """Anteil in Prozent, ab 10 % ohne Komma."""
    return "unter 0,1 %" if x < 0.00095 else f"{z(100 * x + 1e-9, 1 if x < 0.0995 else 0)} %"


def _haupt(D: dict) -> list[str]:
    def x(o, n):
        k = D["orte"][o][n]
        return mdc(k["monat"], k["dd"], k["calmar"])
    return tabelle(["Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten", "2013–2020, SXRV.DE", "1972–2020, Nachbau"], [[t, x(ETF, n), x(LANG, n)] for n, t in WER.items()])


def _pflicht(D: dict) -> list[str]:
    o, g, s, n = D["orte"][ETF], D["gates"], D["startmonate"], D["nachbarn"]

    def calmar(x):
        return [z(o[w][x]["calmar"]) if x in o[w] else "" for w in WER]
    return tabelle(["2013–2020, SXRV.DE", "Kandidat", "Sommerbremse", "Monatswechsel", "A", "Halten"], [
        ["Calmar bei doppelten Kosten", *calmar("doppelt")],
        ["Calmar, Handel zum Schluss desselben Tages", *calmar("schluss")],
        ["Calmar, Handel einen Tag später", *calmar("tag_spaeter")],
        ["Startmonate mit Calmar über Halten, von 85", *(s[w]["gate"] for w in list(WER)[:4]), ""],
        ["Startmonate mit Calmar über A, von 85", *(s[w]["ueber_a"] for w in list(WER)[:3]), "", ""],
        ["Nachbarn mit Calmar über Halten", *(f"{n[w]['ueber_halten']:.0f} von {n[w]['zahl']}" for w in g), "3 von 8", ""],                       # A: taktik-suche-1.md
        ["Käufe und Verkäufe im Jahr", *(z(o[w]["orders_jahr"], 0) for w in list(WER)[:4]), "0"],
        ["Ø Monat bei gleichem größten Rücksetzer (−8,1 %)", *(f"{z(o[w]['gleich_tief']['monat'])} %" for w in WER)]])


def _bedingungen(L: dict, D: dict) -> list[str]:
    k, g, a = L["varianten"][L["kandidat"]], D["gates"]["Kandidat"], D["orte"]
    ja = ["ja" if x else "**nein**" for x in D["bedingungen"].values()]
    return tabelle(["Vorab verlangt", "Ergebnis", "erfüllt"], [
        ["bis 2012: Vorsprung in beiden Hälften der Zeit und in mindestens 7 von 10 Märkten",
         f"{z(k['haelften'][0])} und {z(k['haelften'][1])} Punkte im Monat, {k['maerkte_plus']} von 10 (das schaffen {proz(L['breit_zufall'])} der Zufalls-Kalender)", ja[0]],
        ["Probe 1, bis 2012: höchstens 5 %", f"{proz(L['probe1'])} (A unverändert {proz(L['probe1_a'])}, Halten {proz(L['probe1_halten'])})", ja[1]],
        ["Probe 2, bis 2012 und 2013–2020: höchstens 5 %", f"{proz(D['probe2'])} (A unverändert {proz(D['probe2_a'])}, Halten {proz(D['probe2_halten'])})", ja[2]],
        ["alle sechs Gates 2013–2020", f"Calmar {z(g['ergebnis']['calmar'])}, bei doppelten Kosten {z(g['doppelte_kosten']['calmar'])} (Halten {z(g['massstab']['halten']['calmar'], 3)}). "
         f"Schwächster Nachbar bei {proz(g['nachbar_min'])} statt 70 %. Die anderen drei halten", ja[3]],
        ["höherer Calmar als A, 2013–2020 und 1972–2020", " und ".join(f"{z(a[o]['Kandidat']['calmar'])} gegen {z(a[o]['A']['calmar'])}" for o in (ETF, LANG))
         + ", bei doppelten Kosten " + " und ".join(f"{z(a[o]['Kandidat']['doppelt']['calmar'])} gegen {z(a[o]['A']['doppelt']['calmar'])}" for o in (ETF, LANG)), ja[4]]])


def _index(D: dict) -> list[str]:
    zeilen = []
    for n, titel in MUSTER.items():
        x, (f, e) = D["index"][n], (21, "im Monat") if n.startswith(("Mai", "zweites")) else (1, "am Tag")
        zeilen.append([titel] + [y for j in (0, 1) for y in (f"{z(f * x['depot'][j][0])} gegen {z(f * x['depot'][j][1])} % {e}", proz(x["p"][j]))])
    return tabelle(["Mittel der zehn Märkte, Muster gegen übrige Tage", "bis 2012", "Zufall", "2013–2020", "Zufall"], zeilen)


def _maerkte(L: dict, D: dict) -> list[str]:
    wer = {"Kandidat": L["kandidat"], "Sommerbremse": L["beste"]["S"], "Monatswechsel": L["beste"]["M"]}
    return tabelle(["Vorsprung vor A 2013–2020 bei gleicher Schwankung, Punkte im Monat", *MAERKTE.values()], [[n, *(z(D["varianten"][v]["maerkte_neu"][m], 2, True) for m in MAERKTE)] for n, v in wer.items()])


def _gruppen(L: dict, D: dict) -> list[str]:
    return tabelle(["Gruppe, beste Variante bis 2012", "Vorsprung bis 2012, mit Nachbarn gemittelt", "Zufall in der eigenen Gruppe", "Vorsprung 2013–2020", "Zufall"],
                   [[f"{t}: {D['varianten'][v]['name']}", z(L["varianten"][v]["glatt"], 3, True), proz(L["gruppen"][a]["p"]), z(D["varianten"][v]["depot_neu"], 3, True), proz(D["varianten"][v]["p_neu"])]
                    for a, t in GRUPPEN.items() for v in [L["beste"][a]]])


def _alle(L: dict, D: dict) -> list[str]:
    """Je Zelle: Vorsprung im Welt-Depot bis 2012 / 2013–2020 · Calmar 2013–2020 / 1972–2020."""
    zelle = {str(q): f"{z(a['vorsprung'], 2, True)} / {z(b['depot_neu'], 2, True)} · {z(b['calmar'][0])} / {z(b['calmar'][1])}" for q, a, b in zip(P, L["varianten"], D["varianten"])}
    bremsen, voll = {}, {}
    for q, t in zip(P, VARIANTEN):
        n = name(t)
        if q.get("mal") in (0, 0.5, 0.75):
            wo = n.replace(f"A mal {str(q['mal']).replace('.', ',')}", "").replace(": außerhalb", "").strip()
            bremsen.setdefault({"M": "außer im Fenster " + wo}.get(q["art"], wo.removeprefix("von ")), {})[q["mal"]] = zelle[str(q)]
        else:
            voll.setdefault(n.split(":")[0].split(" auffüllen")[0].replace("letzte", "im Fenster letzte"), {})[q.get("trend", True)] = zelle[str(q)]
    return tabelle(["Weniger halten", "A mal 0", "A mal 0,5", "A mal 0,75"], [[w] + [x.get(m, "") for m in (0, 0.5, 0.75)] for w, x in bremsen.items()]) \
        + tabelle(["Auffüllen", "nur mit Trend", "immer"], [[w, x.get(True, ""), x.get(False, "")] for w, x in voll.items()])


def _passt(E: dict) -> list[str]:
    return tabelle(["Effekt so groß wie in den Aufsätzen", "bringt A im Monat", "besteht Probe 1", "besteht Probe 2"],
                   [[t, f"{z(E['stufen'][k]['vorsprung'], 3)} Punkte", proz(E["stufen"][k]["probe1"]), proz(E["stufen"][k]["probe2"])] for k, t in AUFSATZ.items()])


def text() -> str:
    E, L, D = (protokoll.lade(FAMILIE, x) for x in ("eichen", "lernen", "pruefen"))
    if not (E and L and D):
        raise SystemExit("Erst `eichen`, `lernen` und `pruefen`, dann gibt es Tabellen.")
    teile = [_haupt(D), _index(D), _maerkte(L, D), _bedingungen(L, D), _pflicht(D), _alle(L, D), _gruppen(L, D), _passt(E)]
    return "\n".join(z for t in teile for z in t)
