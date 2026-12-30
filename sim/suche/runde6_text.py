"""Alle Tabellen zu Suche 6 als Markdown: python -m sim.suche.runde6 text

Liest nur die gespeicherten Ergebnisse aus data/suche/trendfonds_neben_a/ und rechnet nichts neu.
"""
from __future__ import annotations

from sim.suche import protokoll, trendfonds
from sim.suche.runde6 import ANDERE, AUFTEILUNGEN, FAMILIE, GRENZE, NAMEN, alle_bedingungen, urteil, waehle

ZEITEN = {"lernen": "Lernen 1985–2012, Nachbau, Rücksetzer an Monatsenden", "pruefen": "Prüfen 2013–2020, echte ETFs und Fonds, täglich"}
GATES = (("calmar", "Calmar über Halten"), ("dd", "Rücksetzer höchstens 20 %"), ("jahre", "60 % der Jahre im Plus"), ("nachbarn", "Nachbarn über 70 %"),
         ("kosten2", "bei doppelten Kosten"), ("trades", "mindestens 30 Verkäufe"))


def z(x, n: int = 2, plus: bool = False) -> str:
    """Zahl mit Komma und richtigem Minus, nie „−0,00“."""
    if x is None or x != x:
        return ""
    if x in (float("inf"), float("-inf")):
        return "keine"
    s = f"{x:+.{n}f}" if plus else f"{x:.{n}f}"
    if float(s) == 0:
        s = s.lstrip("+-")
    return s.replace("-", "−").replace(".", ",")


def p(x) -> str:
    """Anteil in Prozent, unter 1 % mit einer Stelle mehr."""
    return f"{z(100 * x, 1 if x < 0.0995 else 0)} %"


def mdc(monat, dd, calmar) -> str:
    return f"{z(monat)} % / {z(dd, 1)} % / {z(calmar)}"


def tabelle(kopf: list[str], zeilen: list[list]) -> list[str]:
    return ["| " + " | ".join(kopf) + " |", "|" + "---|" * len(kopf)] + ["| " + " | ".join(str(x) for x in r) + " |" for r in zeilen] + [""]


# ---------------------------------------------------------------------------
def _haupt(H: dict, f: str) -> list[str]:
    out, n = [], len(AUFTEILUNGEN)
    for k, titel in ZEITEN.items():
        h = H[k][f]
        m = h["mass"]
        out += [f"**{titel}.** Maßstab A mit halbem Einsatz: {z(m['monat'], 3)} % / {z(m['dd'], 2)} %. In Klammern der Abstand zu A in Punkten pro Monat.", ""]

        def zelle(d, i):
            return f"{z(d['gleich'][i], 3)} ({z(d['vorsprung'][i], 3, True)})"
        out += tabelle(["Aufteilung", "Trendfonds, Dollar", "Trendfonds, Euro", *ANDERE.values()],
                       [[a.name, zelle(h["fonds"], i), zelle(h["fonds"], i + n), *(zelle(h[x], i) for x in ANDERE)] for i, a in enumerate(AUFTEILUNGEN)])
        d, b = h["d"], h["halten"]
        out += [f"Kandidat D mit {z(100 * d['gleich']['einsatz'], 0)} % Einsatz: {z(d['gleich']['monat'], 3)} ({z(d['vorsprung'][0], 3, True)}), voll {z(d['voll']['monat'])} % / {z(d['voll']['dd'], 1)} %. "
                f"Nasdaq mit festem Anteil von {z(100 * b['lam'], 0)} %: {z(b['gleich'], 3)} ({z(b['vorsprung'][0], 3, True)}). "
                + "Ganz ohne Taktik, je zur Hälfte Nasdaq und Trendfonds, " + ", ".join(f"{w} mit {z(100 * h['mischung']['lam'][c], 0)} % des Geldes: {z(h['mischung']['gleich'][c], 3)} ({z(h['mischung']['vorsprung'][c], 3, True)})" for c, w in enumerate(("Dollar", "Euro")))
                + f". A voll: {z(h['a_voll']['monat'], 3)} % / {z(h['a_voll']['dd'], 2)} %.", ""]
    return out


def _namensgroesse(H: dict) -> list[str]:
    def zeile(i, d):
        return [mdc(d[k][f]["fonds"]["monat"][i], d[k][f]["fonds"]["dd"][i], d[k][f]["fonds"]["calmar"][i]) for k, f in (("lernen", "1"), ("pruefen", "1"), ("pruefen", "2"))]
    f = H["pruefen"]["1"]["fonds"]
    return tabelle(["Variante", "Lernen", "Prüfen", "Prüfen, doppelte Kosten", "Größe bei gleichem Rücksetzer, Lernen / Prüfen", "Umsatz Fonds je Jahr", "Verkäufe Prüfen"],
                   [[n, *zeile(i, H), f"{z(H['lernen']['1']['fonds']['lam'][i])} / {z(f['lam'][i])}", z(f["umsatz_zwei"][i], 1), int(f["verkaeufe"][i])] for i, n in enumerate(NAMEN)])


def _gates(E: dict) -> list[str]:
    ja = {True: "ja", False: "**nein**"}
    return [f"Calmar von „Nasdaq halten“ 2013–2020: {z(E['gates'][0]['calmar_halten'])}", ""] + tabelle(
        ["Variante", "Calmar", "bei doppelten Kosten", *(t for _, t in GATES), "alle sechs", "nur zur Information: über „halb Nasdaq, halb Fonds“"],
        [[x["name"], z(x["werte"]["calmar"]), z(x["werte"]["calmar2"]), *(ja[x[k]] for k, _ in GATES), ja[x["alle"]], f"{'ja' if x['mischung'] else 'nein'} ({z(x['werte']['calmar_mischung'])})"] for x in E["gates"]])


def _probe(Z: dict, F: dict, N: str) -> list[str]:
    a = list(Z["arten"])
    out = tabelle(["In derselben Probe", "Probenwert", *(f"{s.replace(' ', '-')}-Stücke" for s in a)], [[k, z(w, 3), *(p(Z["arten"][s]["p"][k]) for s in a)] for k, w in Z["werte"].items()])
    out += [f"Erlaubt sind {p(GRENZE)}, {Z['n']} Fonds ohne Können je Stücklänge. Marke, die der Probenwert schlagen muss: " + ", ".join(f"{s} {z(Z['arten'][s]['marke'], 3)}" for s in a)
            + ". Fonds ohne Können, die in beiden Zeiträumen vor A liegen: " + ", ".join(p(Z["arten"][s]["beide_besser"]) for s in a) + ".", ""]
    out += tabelle(["Nur zur Information", *a], [
        ["beste Variante nur auf Lernen", *(p(Z["arten"][s]["nur_lernen"]) for s in a)], ["beste Variante nur auf Prüfen", *(p(Z["arten"][s]["nur_pruefen"]) for s in a)],
        ["Probe nach Suchregel 2 (schlechterer Zeitraum)", *(p(Z["arten"][s]["alt"]) for s in a)],
        *([f"{N}, {t} (95-%-Marke für den Vorsprung)", *(f"{p(Z['arten'][s]['gewaehlte'][k]['p'])} ({z(Z['arten'][s]['gewaehlte'][k]['marke'], 3, True)})" for s in a)] for k, t in (("lernen", "nur Lernen"), ("pruefen", "nur Prüfen")))])
    if "spanne" in Z:
        s = Z["spanne"]
        out += [f"**Wie genau kennen wir den Vorsprung?** {N}, der echte Fonds in 12-Wochen-Stücken neu gewürfelt ({s['n']} Mal, mit seinem echten Mehrertrag): "
                + ", ".join(f"{t} {z(s[k][1], 3, True)} (90 % zwischen {z(s[k][0], 3, True)} und {z(s[k][2], 3, True)})" for k, t in (("lernen", "Lernen"), ("pruefen", "Prüfen"), ("mittel", "Mittel")))
                + f". In beiden Zeiträumen vor A: {p(s['ueber_null'])}.", ""]
    out += [f"**Fonds zur falschen Zeit** ({F['n']} Verschiebungen um mindestens ein Jahr, nur Bericht): beste Variante mindestens so gut in {p(F['alle'])}. {N}: "
            + ", ".join(f"{t} echt {z(F[k]['echt'], 3, True)}, verschoben im Mittel {z(F[k]['mitte'], 3, True)}, mindestens so gut {p(F[k]['p'])}" for k, t in (("lernen", "Lernen"), ("pruefen", "Prüfen"))) + ".", ""]
    return out


def _eichung(C: dict, H: dict | None) -> list[str]:
    alle = alle_bedingungen(H, C) if H else {}
    return ["Marken: " + ", ".join(f"{k} {z(v, 3)}" for k, v in C["marke"].items()) + f". {C['n0']} Fonds ohne Können je Stücklänge, {C['n1']} erfundene je Zeile.", ""] + tabelle(
        ["Mehrertrag im Jahr", "besteht die Probe", "Probe nach Suchregel 2", "nur Prüfen", "nach Jahren gewichtet", "besteht alle sechs Gates", "Probe und Gates", "alle fünf Bedingungen"],
        [[f"{k} %", *(p(x[f]) for f in ("neu", "alt", "nur Prüfen", "nach Jahren", "gates", "alles")), p(alle[k]) if k in alle else ""] for k, x in C["stufen"].items()])


def _einzelheiten(E: dict) -> list[str]:
    a, b = E["vergleich"]["pruefen"], E["vergleich"]["lang"]
    out = ["**Größe wie im Namen** (Ø Monat / größter Rücksetzer / Calmar)", ""] + tabelle(["", "2013–2020, echte ETFs und Fonds, täglich", "1985–2020 am Stück, Nachbau, Rücksetzer an Monatsenden"],
                                                                                            [[k, mdc(**a[k]), mdc(**b[k])] for k in a])
    out += ["**Nachbarn** (Calmar 2013–2020)", ""] + tabelle(["Nachbar", "Schwelle Fonds", "Calmar"], [[x["name"], z(x["schwelle"], 3), z(x["calmar"])] for x in E["nachbarn"]])
    out += ["**Jahre 2013–2020 in %, Größe wie im Namen:** " + ", ".join(f"{j} {z(x, 1, True)}" for j, x in E["je_jahr"].items()), ""]
    out += ["**Drei Fassungen des Nachbaus und mehr Abschlag** (Lernen, Vorsprung vor A in Punkten pro Monat)", ""] + tabelle(
        ["Nachbau 1985–2009", "Vorsprung Lernen", "Probenwert der besten Variante"], [[f"„{k}“", z(x["vorsprung"], 3, True), z(x["probenwert"], 3)] for k, x in E["nachbau"].items()]
        + [[f"„streng“ und {k} % im Jahr weniger", z(x["vorsprung"], 3, True), z(x["probenwert"], 3)] for k, x in E["abschlag_mehr"].items()])
    out += ["**Andere Körbe und einzelne Fonds** (Prüfen, Vorsprung vor A in Punkten pro Monat)", ""] + tabelle(
        ["Fonds", "Vorsprung Prüfen"], [[k, z(x, 3, True)] for k, x in E["koerbe"].items()] + [[f"nur {k} ({trendfonds.FONDS.get(k, '')})", z(x, 3, True)] for k, x in E["einzeln"].items()])
    out += ["**Nachträglich, nur Information: derselbe Fonds mit niedrigeren Gebühren** (in beiden Zeiträumen)", ""] + tabelle(
        ["weniger Gebühren im Jahr", "Vorsprung Lernen", "Vorsprung Prüfen", "Probenwert der besten Variante", "Calmar 2013–2020", "bei doppelten Kosten", "alle sechs Gates"],
        [[f"{z(float(k), 1)} %", z(x["lernen"], 3, True), z(x["pruefen"], 3, True), z(x["probenwert"], 3), z(x["calmar"], 3), z(x["calmar2"], 3), "ja" if x["gates"] else "nein"] for k, x in E["billiger"].items()])
    out += ["**A allein beim Gate „doppelte Kosten“** (Calmar 2013–2020, einfache / doppelte Kosten, die Latte ist " + z(E["gates"][0]["calmar_halten"], 3) + "): "
            + ", ".join(f"{z(100 * float(k), 0)} % Einsatz {z(x[0], 3)} / {z(x[1], 3)}" for k, x in E["a_allein"].items()) + ".", ""]
    g = E["gleichlauf"]
    out += [f"**Gleichlauf der Monatsergebnisse** (1 = immer gemeinsam, 0 = unabhängig; Dollar / Euro): " + ", ".join(
        f"{t} mit {n} {z(g[k][n][0])} / {z(g[k][n][1])}" for k, t in (("lernen", "Lernen"), ("pruefen", "Prüfen")) for n in ("A", "Nasdaq")) + ". Schwankung des Fonds im Jahr: " + ", ".join(
        f"{t} {z(g[k]['schwankung'][0], 1)} / {z(g[k]['schwankung'][1], 1)} %" for k, t in (("lernen", "Lernen"), ("pruefen", "Prüfen"))) + f". Aufträge im Fonds 2013–2020: {E['fonds_auftraege']}.", ""]
    out += ["**Jahrzehnte** (jedes mit frischem Konto, alles aus dem Nachbau in Euro und an Monatsenden, Maßstab A mit halbem Einsatz in derselben Zeit)", ""]
    out += tabelle(["Zeit", "A halb", "Vorsprung mit Trendfonds", *(f"mit {ANDERE[a]}" for a in ANDERE)],
                   [[k, f"{z(x['mass']['monat'])} % / {z(x['mass']['dd'], 1)} %", *(z(x[a]["vorsprung"], 3, True) for a in ("fonds", *ANDERE))] for k, x in E["jahrzehnte"].items()])
    krisen = list(E["krisen"])
    out += ["**Krisen** (Ergebnis / größter Rücksetzer, durchlaufende Konten, Größe wie im Namen)", ""] + tabelle(
        ["", *krisen], [[k, *(f"{z(E['krisen'][n][k][0], 1, True)} %" + ("" if E["krisen"][n][k][1] is None else f" / {z(E['krisen'][n][k][1], 1)} %") for n in krisen)] for k in E["krisen"][krisen[0]]])
    s = E["startmonate"]
    out += [f"**Startmonate** ({s['zahl']}, Januar 2011 bis Januar 2018, Ende Dezember 2020): Calmar über Halten {s['halten']} (doppelte Kosten {s['halten2']}), auch über „halb Nasdaq, halb Fonds“ {s['mischung']}, "
            f"A mit halbem Einsatz über Halten {s['a_halten']}. Bei gleichem Rücksetzer vor A: {s['gegen_a']}, Vorsprung {z(s['vorsprung'][0], 3, True)} bis {z(s['vorsprung'][2], 3, True)}, Mitte {z(s['vorsprung'][1], 3, True)}.", ""]
    out += ["**Handelszeit** (Prüfen)", ""] + tabelle(["A handelt", "Variante, Größe wie im Namen", "A halb", "Vorsprung bei gleichem Rücksetzer"], [
        [k, mdc(x["monat"], x["dd"], x["calmar"]), f"{z(x['a']['monat'])} % / {z(x['a']['dd'], 1)} %", z(x["vorsprung"], 3, True)] for k, x in E["handelszeit"].items()])
    return out


def text() -> str:
    H, E, Z, F, C = (protokoll.lade(FAMILIE, n) for n in ("haupt", "einzelheiten", "zufall", "falsche_zeit", "eichung"))
    if not H or not E:
        raise SystemExit("Noch nichts gerechnet: python -m sim.suche.runde6 rechnen")
    v, wert = waehle(H)
    out = [f"Gewählte Variante: {NAMEN[v]}, Probenwert {z(wert, 3)}", ""]
    if Z:
        u = urteil(H, E, Z)
        out += tabelle(["Bedingung für das Siegel", "erfüllt"], [[k, "ja" if x else "**nein**"] for k, x in u["bedingungen"].items()]) + [f"Siegel: {'darf auf' if u['siegel_auf'] else 'bleibt zu'}", ""]
    out += ["## Ø Monat in % bei gleichem größten Rücksetzer", "", *_haupt(H, "1"), "## Dasselbe bei doppelten Kosten", "", *_haupt(H, "2"),
            "## Größe wie im Namen: Ø Monat / größter Rücksetzer / Calmar", "", *_namensgroesse(H), "## Gates 2013–2020", "", *_gates(E)]
    if Z and F:
        out += ["## Zufallsprobe", "", *_probe(Z, F, NAMEN[v])]
    if C:
        out += ["## Eichung mit erfundenen Fonds", "", *_eichung(C, H)]
    return "\n".join([*out, f"## Einzelheiten zu „{NAMEN[v]}“", "", *_einzelheiten(E)])
