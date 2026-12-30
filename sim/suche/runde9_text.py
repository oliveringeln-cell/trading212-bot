"""Alle Tabellen zu Suche 9 als Markdown: python -m sim.suche.runde9 text

Liest nur die gespeicherten Ergebnisse aus data/suche/messung/ und rechnet nichts neu.
"""
from __future__ import annotations

from sim.suche import messung as ms, protokoll
from sim.suche.runde6_text import tabelle, z
from sim.suche.runde9 import ECHT, FAMILIE, LANG, bedingungen

NAME = {"sp500": "S&P 500", "nasdaq": "Nasdaq", "dax": "DAX", "ftse": "FTSE 100", "cac": "CAC 40", "smi": "SMI", "aex": "AEX", "nikkei": "Nikkei", "hsi": "Hang Seng", "SXR8.DE": "S&P-500-ETF in Euro"}
WAS = {"S20": "**A heute:** Streuung der letzten 20 Tage", "S10": "dasselbe, 10 Tage", "S60": "dasselbe, 60 Tage", "SG94": "Schlusskurse, jeder Tag zählt 6 % weniger als der danach", "SG97": "dasselbe, 3 % weniger",
       "SM": "Schlusskurse, Mittel aus 1, 5, 20 Tagen", "SF": "wie SG94, fallende Tage doppelt", "H20": "Hoch-Tief, 20 Tage", "H10": "Hoch-Tief, 10 Tage", "H5": "Hoch-Tief, 5 Tage",
       "HG94": "Hoch-Tief, jeder Tag zählt 6 % weniger als der danach", "HG97": "dasselbe, 3 % weniger", "HM": "Hoch-Tief, Mittel aus 1, 5, 20 Tagen", "HM60": "Hoch-Tief, Mittel aus 5, 20, 60 Tagen",
       "HF": "wie HG94, fallende Tage doppelt", "HL": "Hoch-Tief, gelernte Gewichte", "V": "Optionen (VIX, VXN)", "VS": "halb Optionen, halb S20", "VH": "halb Optionen, halb H20", "VG": "halb Optionen, halb HG94",
       "VM": "halb Optionen, halb HM", "VL": "Optionen und Hoch-Tief, gelernte Gewichte"}
ORT = {ECHT: "ETF 2013–2020", LANG: "lange Zeit"}
GATES = (("calmar", "Calmar über Halten"), ("dd", "Rücksetzer höchstens 20 %"), ("jahre", "60 % der Jahre im Plus"), ("nachbarn", "Nachbarn über 70 %"), ("kosten2", "bei doppelten Kosten"), ("trades", "mindestens 30 Verkäufe"))
JA = {True: "ja", False: "**nein**"}


def pz(x, n: int = 1) -> str:
    """Anteil als Prozentzahl."""
    return "" if x is None else f"{z(100 * x, n)} %"


def _daten(D: dict) -> list[str]:
    def jahre(w):
        return "keine" if not w else f"{w[0]}–{w[-1]}"
    return tabelle(["Markt", "Kurse ab", "weggelassen", "Tage danach", "davon ohne brauchbares Hoch und Tief", "Datenfehler"],
                   [[NAME[n], x["von"], jahre(x["weg"]), x["tage"], x["ohne_spanne"], len(x["datenfehler"])] for n, x in D.items()])


def _wege(t: dict) -> dict:
    return dict(zip(t["arten"], t["weg"]))


def _alle(W: dict, N: dict) -> list[str]:
    lernen, pruefen = (_wege(x["kurs"]) | {k: v for k, v in _wege(x["optionen"]).items() if k in ms.OPTIONEN} for x in (W, N["pruefen"]))
    a, zeilen, gegen = N["alle"], [], lambda x: f"{z(100 * (x - 1), 0, True)} %"
    e, l = a["zeiten"][ECHT], a["zeiten"][LANG]
    for i, art in enumerate(a["arten"]):
        m = a["maerkte"]["kurs" if art in ms.KURS else "optionen"]
        j = m["arten"].index(art)
        besser = sum(c[j] > c[0] for c in m["calmar"].values())
        zeilen.append([i + 1, art, WAS[art], pz(lernen[art]), pz(pruefen[art]), z(e["calmar"][i], 3), *(("", "") if art == "S20" else (gegen(a["gegen_a"][i][0]), gegen(a["ohne_2020"][i][0]))), z(e["calmar_doppelt"][i], 3), z(l["calmar"][i], 3), z(l["calmar_doppelt"][i], 3),
                       "" if art == "S20" else f"{besser} von {len(m['calmar'])}", "" if a["probe"][i] is None else pz(a["probe"][i]), "" if art == "S20" else f"{z(100 * e['absturz'][i], 0, True)} %"])
    lauf, (echt, ohne) = list(a["maerkte"]["kurs"]["gleichlauf"].values()), ([x[0] for x in a[k][1:]] for k in ("gegen_a", "ohne_2020"))
    return tabelle(["Nr.", "Kürzel", "Messung", "Weg bis 2012", "Weg 2013–2020", "Calmar ETF 2013–2020", "gegen A", "gegen A ohne Februar bis April 2020", "doppelte Kosten", f"Calmar ab {a['zeiten'][LANG]['von'][:4]}", "doppelte Kosten", "besser als A in", "Gewinn-Probe", "gegen S20 an den Absturz-Tagen ab 2013"], zeilen) + [
        "Gleichlauf der Rangfolgen (1 = dieselbe Reihenfolge, 0 = kein Zusammenhang) der 22 Messungen: " + ", ".join(
            f"{ORT[o]} Calmar und Vorhersage {z(x['gleichlauf_weg'])}, Calmar und Anzeige an den {x['absturz_tage']} Absturz-Tagen {z(x['gleichlauf_absturz'])}" for o, x in a["zeiten"].items())
        + f". Neun Märkte, 16 Messungen, Calmar und Vorhersage: im Mittel {z(sum(lauf) / len(lauf))}, von {z(min(lauf))} bis {z(max(lauf))}.",
        f"ETF 2013–2020, Calmar gegen A: von {z(min(echt), 3)} bis {z(max(echt), 3)}. Zeigt jede Messung nur von Februar bis April 2020 dasselbe wie A: von {z(min(ohne), 3)} bis {z(max(ohne), 3)}.",
        "Märkte in ihrer Währung, Calmar gegen A: " + "; ".join(f"{NAME[n]} ab {m['von'][n][:4]} " + ", ".join(f"{k} {z(x / c[0])}" for k, x in zip(m["arten"][1:], c[1:])) for m in [a["maerkte"]["optionen"]] for n, c in m["calmar"].items()) + ".", ""]


def _je_markt(W: dict, N: dict, paar: list[str]) -> list[str]:
    def zelle(quelle, art, markt):
        t = quelle["optionen" if art in ms.OPTIONEN else "kurs"]
        w = [t["je_zelle"].get(f"{markt} {n}") for n in ms.ZEITRAEUME]
        return "" if w[0] is None else " / ".join(pz(x[t["arten"].index(art)]) for x in w)
    return tabelle(["Weg zur Zukunft, nächste 10 / 20 Tage", *(f"{a}, {t}" for a in paar for t in ("bis 2012", "2013–2020"))],
                   [[NAME[m], *(zelle(q, a, m) for a in paar for q in (W, N["pruefen"]))] for m in ms.NAMEN])


def _sicher(B: dict) -> list[str]:
    s = B["sicherheit"]
    return [f"**{B['wahl']} auf „Prüfen“:** Weg {pz(B['weg'])}, typischer Fehler {z(B['typisch'], 3)} statt {z(B['typisch_a'], 3)}. Neu gezogen in Stücken von 60 Wochentagen: über null in {pz(s['60']['ueber_null'], 2)}, "
            f"90 % zwischen {pz(s['60']['von'])} und {pz(s['60']['bis'])} (120 Tage: {pz(s['120']['ueber_null'], 2)}, {pz(s['120']['von'])} bis {pz(s['120']['bis'])}). Bestätigt: {JA[B['bestaetigt']]}.", ""]


def _gewinn(E: dict, art: str) -> list[str]:
    out = [f"**{art}, k = {z(E['taktik']['messung']['faktor'], 4)}**", ""]
    zeilen = []
    for o, e in E["zeiten"].items():
        for w, name in (("neu", f"A mit {art}"), ("a", "A"), ("halten", "Halten")):
            x = e[w]
            zeilen.append([f"{ORT[o]} ({e['von']} bis {e['bis']})", name, f"{z(x['monat'], 3)} %", f"{z(x['dd'])} %", z(x["calmar"], 3), z(x["calmar_doppelt"], 3), "" if w == "halten" else f"{z(x['gleich']['monat'], 3)} %", x["verkaeufe"]])
    out += tabelle(["Zeitraum", "", "Ø Monat", "größter Rücksetzer", "Calmar", "doppelte Kosten", "Ø Monat bei gleichem Rücksetzer", "Verkäufe"], zeilen)
    out += [" ".join(f"{ORT[o]}: mittlerer Einsatz {pz(e['einsatz'])} statt {pz(e['einsatz_a'])}, Abstand zu A im Mittel {z(100 * e['abstand'], 1)} Punkte, an {pz(e['tage_ab_10'])} der Tage mindestens 10." for o, e in E["zeiten"].items()), ""]
    g, h = E["gates"], E["gates"]["massstab"]["halten"]["calmar"]
    out += ["Gates 2013–2020: " + ", ".join(f"{t} {JA[g['gates'][k]]}" for k, t in GATES) + f". Schlechtester Nachbar {pz(g['nachbar_min'], 0)} vom Calmar.", ""]
    out += tabelle(["Nachbar", "Calmar ETF 2013–2020", "besser als Halten", "Calmar lange Zeit"], [[n["taktik"], z(n["calmar"], 3), JA[n["calmar"] > h], z(l["calmar"], 3)] for n, l in zip(g["nachbarn"], E["nachbarn_lang"])])
    s, zeit = E["startmonate"], {"eroeffnung": "nächste Eröffnung", "schluss": "Schluss desselben Tages", "tag_spaeter": "einen Tag später"}
    out += [f"Startmonate: Calmar-Gate hält in {s['gate']} von {s['zahl']} (A {s['gate_a']}), bei doppelten Kosten {s['gate_doppelt']} (A {s['gate_a_doppelt']}). Besser als A in {s['gegen_a']}, bei doppelten Kosten in {s['gegen_a_doppelt']}.",
            "Handelszeit (Calmar, in Klammern A): " + ", ".join(f"{t} {z(E['handelszeit']['neu'][k]['calmar'])} ({z(E['handelszeit']['a'][k]['calmar'])})" for k, t in zeit.items()) + f". Aufträge im Jahr {z(E['auftraege']['neu'], 0)} (A {z(E['auftraege']['a'], 0)}).",
            "Monate neu gezogen, Anteil mit Vorsprung vor A: " + ", ".join(f"{ORT[o]} Rendite {pz(x['rendite'], 0)}, Rücksetzer {pz(x['dd'], 0)}, Calmar {pz(x['calmar'], 0)}" for o, x in E["sicher"].items()) + ".",
            "Abstürze (Ergebnis / tiefster Stand, in Klammern A): " + ", ".join(f"{x['name']} {z(x['neu'][0], 1)} / {z(x['neu'][1], 1)} % ({z(x['a'][0], 1)} / {z(x['a'][1], 1)} %)" for x in E["abstuerze"]) + ".", ""]
    return out


def _maerkte(M: dict, art: str) -> list[str]:
    teil = {"bis_2012": "bis 2012", "ab_2013": "2013–2020", "lang": "zusammen"}
    return tabelle([f"Calmar mit {art} (A)", "k", "ab", *teil.values(), "Halten, zusammen"],
                   [[NAME[n], z(x["k"], 3), (x.get("lang") or x["ab_2013"])["von"], *(f"{z(x[t]['neu']['calmar'], 3)} ({z(x[t]['a']['calmar'], 3)})" if t in x else "" for t in teil), z((x.get("lang") or x["ab_2013"])["halten"]["calmar"], 3)] for n, x in M.items()])


def _probe(P: dict, art: str) -> list[str]:
    zwei = lambda x: " / ".join(z(v) for v in x)
    zeilen = [[f"**{art}, Korrektur verschoben (angemeldet)**", zwei(P["probe"]["echt"]), zwei(P["probe"]["mitte"]), f"**{pz(P['probe']['p'])}**", pz(P["probe"]["a_unveraendert"])],
              [f"{art}, alle {P['alle']['zahl']} möglichen Verschiebungen", zwei(P["alle"]["echt"]), zwei(P["alle"]["mitte"]), pz(P["alle"]["p"]), pz(P["alle"]["a_unveraendert"])],
              [f"{art}, ganze Messung verschoben (Suche 3)", zwei(P["leicht"]["echt"]), zwei(P["leicht"]["mitte"]), pz(P["leicht"]["p"]), pz(P["leicht"]["a_unveraendert"])]]
    zeilen += [[f"{pz(float(k), 0)} der Zukunft geschenkt", zwei(x["echt"]), zwei(x["mitte"]), pz(x["p"]), ""] for k, x in P["rein"].items()]
    return tabelle(["Gewinn-Probe", "Calmar gegen A, ETF / lang", "verschoben, Mitte", "mindestens so gut", "A unverändert bekäme"], zeilen)


def _eichung(C: dict) -> list[str]:
    name = lambda k: k if not k[0].isdigit() else f"{pz(float(k), 0)} des Wegs"
    return [f"Eichung mit {C['erfunden']} erfundenen Messungen je Zeile, je {C['zahl']} Verschiebungen. Die Probe taugt: {JA[C['taugt']]}.", ""] + tabelle(
        ["Erfundene Messung", "besteht die Gewinn-Probe", "in beiden Zeiträumen besser als A", "Calmar gegen A in der Mitte, ETF / lang"],
        [[name(k), pz(x["bestanden"], 0), pz(x["besser_in_beiden"], 0), " / ".join(z(v) for v in x["mitte"])] for k, x in C["stufen"].items()])


def _geschenkt(G: dict) -> list[str]:
    return tabelle(["Geschenkte Zukunft (Calmar / Sharpe / Ø Monat bei 15 % Rücksetzer)", "Mittel über zehn Orte", "ETF 2013–2020"],
                   [[k, *(" / ".join(z(v) for v in y) for y in (x["mittel"], x["orte"][ECHT]))] for k, x in G.items()])


def _warum(X: dict) -> list[str]:
    out = [f"**{X['art']}:** {X['tage']} Tage, an {pz(X['bremse_an'], 0)} davon greift die Bremse (Trend an, S20 über 20). Calmar gegen A: echt {' / '.join(z(v) for v in X['echt'])}, erfunden ohne Irrtum {' / '.join(z(v) for v in X['erfunden'])}.", ""]
    out += tabelle(["Tage", "Zahl", "Abschnitte", "echte Messung gegen S20", "erfundene", "Calmar gegen A, wenn die echte nur dort so viel wüsste"],
                   [[k, x["tage"], len(x["beginn"]), pz(x["ist"]), pz(x["soll"]), " / ".join(z(v) for v in x["mit_wissen"])] for k, x in X["gruppen"].items()])
    erste = next(iter(X["gruppen"].values()))["beginn"]
    return out + ["Beginn der Abschnitte mit Absturz-Tagen: " + ", ".join(erste) + ".", "Ein Viertel geschenkte Zukunft, Calmar gegen A: " + ", ".join(f"{k} {' / '.join(z(v) for v in x)}" for k, x in X["herkunft"].items()) + ".", ""]


def text() -> str:
    lade = lambda n: protokoll.lade(FAMILIE, n)
    W = lade("wahl")
    if not W:
        return "Noch nichts gerechnet."
    if not W["wahl"]:
        return "Keine Messung sagt besser voraus als A. Die Suche ist zu Ende."
    paar, C, N, q = list(dict.fromkeys((W["wahl"], W["sieger"]))), lade("eichung"), lade("neben"), lade("neben")["qlike"]
    B, E, P = ({a: lade(f"{n}_{a}") for a in paar} for n in ("bestaetigung", "gewinn", "probe"))
    out = ["## Daten", "", *_daten(lade("daten")), "## Die 22 Messungen", "", *_alle(W, N),
           f"Sieger ohne Optionen {W['sieger']}, beste nach der 90-%-Regel mit Optionen {W['option']} (besser in {W['option_besser_in']} von 4). **Gewählt: {W['wahl']}.**", "",
           "Mit Optionen verglichen (bis 2012, nur USA, dieselben Tage): " + ", ".join(f"{a} {pz(x)}" for a, x in _wege(W["optionen"]).items()) + ".", "", *_je_markt(W, N, paar)]
    for a in paar:
        out += _sicher(B[a])
    out += ["## Gewinn", ""]
    for a in paar:
        out += [*_gewinn(E[a], a), *_maerkte(lade("maerkte_" + a), a), *_probe(P[a], a)]
    b = bedingungen(B[W["wahl"]], E[W["wahl"]], P[W["wahl"]], C["taugt"])
    out += [*_eichung(C), f"**Bedingungen fürs Siegel ({W['wahl']}):** " + ", ".join(f"{k} {JA[v]}" for k, v in b.items()) + ".", ""]
    out += ["## Nebenfragen", "", *_geschenkt(N["geschenkt"])]
    for a in paar:
        out += _warum(N["warum"][a])
    out += [f"**Anderes Fehlermaß (QLIKE):** ohne Optionen {q['sieger']}, mit Optionen {q['option']}, gewählt würde {q['wahl']}.", ""]
    if q["anders"]:
        x, a = q["anders"], q["wahl"]
        b = bedingungen(x["bestaetigung"], x["gewinn"], x["probe"], C["taugt"])
        out += [*_sicher(x["bestaetigung"]), *_gewinn(x["gewinn"], a), *_maerkte(x["maerkte"], a), *_probe(x["probe"], a), f"Bedingungen fürs Siegel ({a}, nur zur Information): " + ", ".join(f"{k} {JA[v]}" for k, v in b.items()) + ".", ""]
    return "\n".join(out)
