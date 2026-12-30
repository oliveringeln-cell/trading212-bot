"""Alle Tabellen zu Suche 8 als Markdown: python -m sim.suche.runde8 text

Liest nur die gespeicherten Ergebnisse aus data/suche/bitcoin_neben_a/ und rechnet nichts neu.
"""
from __future__ import annotations

from sim.suche import protokoll
from sim.suche.runde6_text import GATES, mdc, p, tabelle, z
from sim.suche.runde8 import ANDERE, FAMILIE, GANZ, GRENZE, HAELFTEN, KANDIDAT, OHNE, SEIT_2012, STUECKE, VARIANTEN, ZEITEN, urteil

NAMEN = [v.name for v in VARIANTEN]
K = NAMEN[KANDIDAT]
GROSS = [i for i, v in enumerate(VARIANTEN) if v.regel == 0]            # die drei Plätze mit Bremse, nur dort gibt es Gold, S&P 500 und Geldmarkt zum Vergleich
ALLE_ZEITEN = (*ZEITEN, SEIT_2012)
JA = {True: "ja", False: "**nein**"}


def prozent(x, n: int = 0) -> str:
    """0,5 -> +50 %"""
    return f"{z(100 * x, n, True)} %"


def mit(x, d) -> str:
    return f"{z(x, 3)} ({z(d, 3, True)})"


def _urteil(u: dict) -> list[str]:
    n, x = u["beste_alternative"]
    return tabelle(["Bedingung für das Siegel", "erfüllt"], [[k, JA[bool(v)]] for k, v in u["bedingungen"].items()]) + [
        f"Siegel: {'darf auf' if u['siegel_auf'] else 'bleibt zu'}. Beste einfache Alternative 2013–2020: {n} ({z(x, 3, True)}).", ""]


def _haupt(H: dict, f: str) -> list[str]:
    h = {n: H[n][f] for n in ALLE_ZEITEN if f in H[n]}
    out = ["A mit halbem Einsatz: " + ", ".join(f"{n} {z(x['mass']['monat'], 3)} % bei {z(x['mass']['dd'], 2)} %" for n, x in h.items()) + ". In Klammern der Abstand zu A in Punkten pro Monat.", ""]
    out += tabelle(["Bitcoin nach der Regel", *h], [[n, *(mit(x["bitcoin"]["gleich"][i], x["bitcoin"]["vorsprung"][i]) for x in h.values())] for i, n in enumerate(NAMEN)])
    andere = [a for n in ANDERE for a in (n, n + ", nach der Regel")] + ["Bitcoin halten", "Bitcoin halten, oft angeglichen"]
    out += [f"**Etwas anderes im selben Platz**, Größe wie „{K}“", ""]
    out += tabelle(["", *h], [[a, *(mit(x[a]["gleich"][KANDIDAT], x[a]["vorsprung"][KANDIDAT]) for x in h.values())] for a in andere]
                   + [["A allein, so viel Einsatz, dass es so tief fällt wie A mit Bitcoin (Größe aus dem Namen)", *(f"{z(x['A mit mehr Einsatz']['monat'][KANDIDAT], 3)} % mit {z(100 * x['A mit mehr Einsatz']['einsatz'][KANDIDAT], 0)} % Einsatz, A mit Bitcoin {z(x['bitcoin']['monat'][KANDIDAT], 3)} %" for x in h.values())]])
    x = h[GANZ]
    out += [f"**{GANZ}, alle drei Plätze mit Bremse**", ""] + tabelle(["", *(NAMEN[i].split(", ")[1] for i in GROSS)], [["Bitcoin nach der Regel", *(mit(x["bitcoin"]["gleich"][i], x["bitcoin"]["vorsprung"][i]) for i in GROSS)]]
                                                                      + [[a, *(mit(x[a]["gleich"][i], x[a]["vorsprung"][i]) for i in GROSS)] for a in andere])
    return out


def _groesse(H: dict) -> list[str]:
    b = {n: H[n]["1|0"] for n in ALLE_ZEITEN}
    out = tabelle(["Größe aus dem Namen", *ALLE_ZEITEN], [[n, *(mdc(x["bitcoin"]["monat"][i], x["bitcoin"]["dd"][i], x["bitcoin"]["calmar"][i]) for x in b.values())] for i, n in enumerate(NAMEN)]
                  + [["A voll", *(mdc(**x["A voll"]) for x in b.values())]]
                  + [["Nasdaq halten", *(f"{z(H[n]['halten']['monat'])} % / {z(H[n]['halten']['dd'], 1)} %" for n in ALLE_ZEITEN)], ["höherer Calmar von A (voll oder halb)", *(z(H[n]["halten"]["a_calmar"], 3) for n in ALLE_ZEITEN)]])
    a, x = H[GANZ]["anteil"], b[GANZ]["bitcoin"]
    zwei = H[GANZ].get("2|0")
    out += tabelle([f"{GANZ}", "Bitcoin im Schnitt, % des Kontos", "höchstens", "Tage mit Bitcoin", "im Schnitt an diesen Tagen", "Umsatz in Bitcoin, Konten je Jahr", "Verkäufe", "Größe bei gleichem Rücksetzer", "Calmar bei doppelten Kosten"],
                   [[n, z(a[i]["mittel"], 1), z(a[i]["hoechstens"], 1), p(a[i]["dabei"]), z(a[i]["wenn_dabei"], 1), z(x["umsatz_zwei"][i], 2), int(x["verkaeufe"][i]), z(x["lam"][i]), z(zwei["bitcoin"]["calmar"][i], 3) if zwei else ""] for i, n in enumerate(NAMEN)])
    return out


def _abschlag(B: dict) -> list[str]:
    out = []
    for art, titel in (("anteile", "Mehrertrag im einfachen Mittel (entscheidet)"), ("logarithmus", "Mehrertrag mit Zinseszins (nur Bericht)")):
        out += [f"**{titel}.** Vorsprung vor A in Punkten pro Monat, {GANZ} / {HAELFTEN[0]} / {HAELFTEN[1]}", ""]
        out += tabelle(["Bitcoin behält", "Mehrertrag im Jahr", "Kursanstieg im Jahr", *NAMEN],
                       [[f"{100 * float(a):.0f} %", prozent(x["zahlen"][GANZ]["mehrertrag"]), " / ".join(prozent(x["zahlen"][n]["anstieg"]) for n in ZEITEN), *(" / ".join(z(x["vorsprung"][n][i], 3, True) for n in ZEITEN) for i in range(len(NAMEN)))]
                        for a, x in B[art].items()])
    x = B["anteile"]
    out += [f"**„{K}“ auch mit Zins und mit doppelten Kosten**, {GANZ} / {HAELFTEN[0]} / {HAELFTEN[1]}", ""] + tabelle(
        ["Bitcoin behält", "wie gerechnet", "freies Geld mit Geldmarktzins", "doppelte Kosten"], [[f"{100 * float(a):.0f} %", *(" / ".join(z(y[k][n][KANDIDAT], 3, True) for n in ZEITEN) for k in ("vorsprung", "mit_zins", "doppelte_kosten"))] for a, y in x.items()])
    out += ["Jede Hälfte für sich halbiert: " + ", ".join(f"{n} {z(y['vorsprung'][KANDIDAT], 3, True)}" for n, y in B["je_haelfte"].items()) + ".", ""]
    o = B["ohne"]
    out += tabelle(["Vorsprung vor A", *NAMEN], [[f"ohne die 20 besten Tage, {n}", *(z(v, 3, True) for v in o["ohne die 20 besten Tage"][n])] for n in ZEITEN]
                   + [[f"{n}, also {rest}", *(z(v, 3, True) for v in o[n][rest])] for n, (rest, _, _) in OHNE.items()])
    out += ["Die 20 besten Tage: " + ", ".join(f"{x['tag']} ({prozent(x['plus'])})" for x in B["beste_tage"]) + ".", ""]
    return out


def _ab(x: float) -> str:
    return "immer" if x == float("-inf") else "nie" if x == float("inf") else prozent(x)


def _schwelle(S: dict) -> list[str]:
    out = ["**Ab diesem Kursanstieg im Jahr lohnt sich der Platz** (echter Verlauf, jeden Tag gleich viel abgezogen; normale / doppelte Kosten)", ""]
    out += tabelle(["", *NAMEN], [[n, *(f"{_ab(a)} / {_ab(b)}" for a, b in zip(x["ab"]["normale Kosten"], x["ab"]["doppelte Kosten"]))] for n, x in S.items()])
    zeig = [i for i, g in enumerate(S[GANZ]["anstieg"]) if round(100 * g) in (-60, -40, -20, 0, 10, 20, 30, 40, 50, 60, 80, 100, 130, 160, 200)]
    out += [f"**Vorsprung vor A bei diesem Kursanstieg, {GANZ}**", ""] + tabelle(["Kursanstieg im Jahr", *NAMEN], [[prozent(S[GANZ]["anstieg"][i]), *(z(v, 3, True) for v in S[GANZ]["vorsprung"][i])] for i in zeig])
    return out


def ab_stufe(werte: dict) -> str:
    """Ab welchem Kursanstieg liegt der Wert über null? Zwischen zwei gerechneten Stufen geradeaus verbunden. werte: Anstieg -> Vorsprung."""
    g, y = zip(*sorted(werte.items()))
    unten = [i for i, v in enumerate(y) if v <= 0]
    if not unten:
        return f"unter {prozent(g[0])}"
    i = unten[-1]
    return f"über {prozent(g[i])}" if i == len(g) - 1 else prozent(g[i] - y[i] * (g[i + 1] - g[i]) / (y[i + 1] - y[i]))


def _ueberblick(W: dict, W2: dict | None) -> list[str]:
    """Frage 2 auf einen Blick: der Kandidat je Kursanstieg und Annahme, in jeder Zelle 4-Wochen- / 12-Wochen-Stücke."""
    i, spalten = KANDIDAT, {}
    for name, w in (("so wild wie 2013–2020", W), ("halb so wild", W2 or {})):
        for k, x in w.items():
            rho, stueck, g = k.split("|")
            spalten.setdefault(f"{name}, Gleichlauf {z(float(rho), 1)}", {}).setdefault(stueck, {})[float(g)] = x
    stufen = sorted({g for s in spalten.values() for y in s.values() for g in y})

    def zeile(titel, f):
        return [titel, *(" / ".join(f(y) for y in s.values()) for s in spalten.values())]

    def bei(g, f):
        return lambda y: f(y[g]) if g in y else "–"
    return [f"**Auf einen Blick**, „{K}“, Vorsprung im Mittel, {' / '.join(STUECKE)}", ""] + tabelle(
        ["Kursanstieg im Jahr", *spalten], [zeile(prozent(g), bei(g, lambda x: z(x["mittel"][i], 3, True))) for g in stufen]
        + [zeile("im Mittel über null ab", lambda y: ab_stufe({g: x["mittel"][i] for g, x in y.items()})), zeile("in 95 von 100 Fällen über null ab", lambda y: ab_stufe({g: x["quantile"][0][i] for g, x in y.items()})),
           zeile("bei 0 %: in 1 von 20 Fällen schlechter als", bei(0.0, lambda x: z(x["quantile"][0][i], 3, True))), zeile("bei 0 %: hinter A", bei(0.0, lambda x: p(1 - x["ueber_null"][i]))),
           zeile("bei 0 %: Konto irgendwann 10 % unter dem Hoch", bei(0.0, lambda x: p(x["not_aus"][i])))])


def _welten(W: dict, alle: bool = True) -> list[str]:
    out, gruppen = [], {}
    for k, x in W.items():
        rho, stueck, g = k.split("|")
        gruppen.setdefault((rho, stueck), []).append((float(g), x))
    for (rho, stueck), zeilen in gruppen.items():
        out += [f"**Neu gewürfelte Wochen, {stueck.replace(' ', '-')}-Stücke, Gleichlauf mit dem Nasdaq {z(float(rho), 1)}.** „{K}“", ""]
        i = KANDIDAT
        out += tabelle(["Kursanstieg im Jahr", "Vorsprung im Mittel", "in 90 % der Fälle", "vor A", "in der Größe aus dem Namen: Ø Monat gegen A", "in 90 % der Fälle", "größter Rücksetzer in der Mitte / in 1 von 20 Fällen", "über 10 %"],
                       [[prozent(g), z(x["mittel"][i], 3, True), f"{z(x['quantile'][0][i], 2, True)} bis {z(x['quantile'][4][i], 2, True)}", p(x["ueber_null"][i]), z(x["name_mittel"][i], 3, True),
                         f"{z(x['name_quantile'][0][i], 2, True)} bis {z(x['name_quantile'][2][i], 2, True)}", f"{z(x['dd'][1][i], 1)} / {z(x['dd'][0][i], 1)} %", p(x["not_aus"][i])] for g, x in zeilen])
        if alle:
            out += ["Alle Varianten, Vorsprung im Mittel / Ø Monat gegen A in der Größe aus dem Namen", ""] + tabelle(
                ["Kursanstieg im Jahr", *NAMEN], [[prozent(g), *(f"{z(a, 3, True)} / {z(b, 3, True)}" for a, b in zip(x["mittel"], x["name_mittel"]))] for g, x in zeilen])
    return out


def _proben(P: dict) -> list[str]:
    s = list(STUECKE)
    out = [f"**(a) Bitcoin ohne Aufschlag**, {P['n']} erfundene Märkte je Stücklänge, erlaubt {p(GRENZE)}. So viele sind neben A mindestens so gut", ""]
    out += tabelle(["", f"Vorsprung {GANZ}", *(f"{GANZ}, {x}" for x in s), *(f"{h}, {x}" for h in HAELFTEN for x in s), *(f"schlechtere Hälfte, {x}" for x in s)],
                   [[n, z(P["echt"][GANZ][i], 3, True), *(p(P["a"][x]["p"][GANZ][i]) for x in s), *(p(P["a"][x]["p"][h][i]) for h in HAELFTEN for x in s), *(p(P["a"][x]["schlechtere"][i]) for x in s)] for i, n in enumerate(NAMEN)])
    out += [f"„{K}“: Vorsprung der erfundenen Märkte in der Mitte " + ", ".join(f"{z(P['a'][x]['mitte'][GANZ][KANDIDAT], 3, True)} ({x})" for x in s) + ", 95 von 100 liegen unter "
            + ", ".join(f"{z(P['a'][x]['q95'][GANZ][KANDIDAT], 3, True)} ({x})" for x in s) + ". Beste der sechs Varianten: " + ", ".join(f"{p(P['a'][x]['beste_von_sechs'])} ({x})" for x in s) + ".", ""]
    for feld, titel in (("b", "(b) Richtige Zeit: das ganze Soll verschoben"), ("b_nur_drittel", "(b) Nur die Drittel verschoben, die Bremse bleibt in echter Zeit (nur Bericht)")):
        b = P[feld]
        out += [f"**{titel}**, erlaubt {p(GRENZE)}", ""] + tabelle(
            ["", *(f"{h}: echt / verschoben in der Mitte" for h in HAELFTEN), *HAELFTEN, "beide Hälften (entscheidet)", "Mittel der Hälften"],
            [[n, *(f"{z(P['echt'][h][NAMEN.index(n)], 3, True)} / {z(x['mitte'][h], 3, True)}" for h in HAELFTEN), *(p(x[h]) for h in HAELFTEN), p(x["beide"]), p(x["mittel"])] for n, x in b.items()])
    x = P["b"][K]["zahl"]
    out += [f"Mögliche Verschiebungen: {x[HAELFTEN[0]]} und {x[HAELFTEN[1]]}.", ""]
    return out


def _eichung(C: dict) -> list[str]:
    out = ["Marken: " + ", ".join(f"{k} {z(v, 3, True)}" for k, v in C["marke"].items()) + f". {C['n0']} Märkte ohne Aufschlag je Stücklänge, {C['n1']} je Zeile der ersten Tabelle, {C['n2']} je Zeile der zweiten.", ""]
    out += tabelle(["Mehrertrag im Jahr", "Vorsprung in der Mitte", "Probe (a) bestanden", "dieselbe mit der schlechteren Hälfte", "mit dem Mittel, beide über null"],
                   [[f"{m} %", z(x["Vorsprung in der Mitte"], 3, True), p(x["ganze Zeit"]), p(x["schlechtere Hälfte"]), p(x["Mittel, beide über null"])] for m, x in C["a"].items()])
    spalten = ["besser als A in beiden Hälften", "sechs Gates", "Calmar über A", "Probe (a)", "Probe (b)", "halber Mehrertrag, beide Hälften", "ohne beste Tage, 2013, 2017", "besser als jede Alternative", "alles zusammen"]
    out += tabelle(["erfundener Markt", "Mehrertrag im Jahr, Mitte (90 %)", "Vorsprung in der Mitte", *spalten],
                   [[n, f"{z(100 * x['mehrertrag'][1], 0)} % ({z(100 * x['mehrertrag'][0], 0)} bis {z(100 * x['mehrertrag'][2], 0)})", z(x["vorsprung"][GANZ], 3, True), *(p(x["anteile"][s]) for s in spalten)] for n, x in C["b"].items()])
    out += tabelle(["erfundener Markt", *(t for _, t in GATES), *(f"(b) {k}" for k in ("beide", "mittel", *HAELFTEN))],
                   [[n, *(p(x["anteile"][f"Gate {k}"]) for k, _ in GATES), *(p(x["anteile"][f"(b) {k}"]) for k in ("beide", "mittel", *HAELFTEN))] for n, x in C["b"].items()])
    return out


def _einzelheiten(E: dict) -> list[str]:
    out = [f"**Gates {GANZ}.** Calmar von „Nasdaq halten“ {z(E['calmar_halten'], 3)}, von A {z(E['a_calmar'], 3)} (der höhere aus voll und halb)", ""]
    out += tabelle(["Variante", "Calmar", "doppelte Kosten", "schlechtester Nachbar", "Jahre im Plus", "Verkäufe", *(t for _, t in GATES), "alle sechs"],
                   [[x["name"], z(x["werte"]["calmar"], 3), z(x["werte"]["calmar2"], 3), z(x["werte"]["nachbar_min"], 3), p(x["werte"]["jahre_plus"]), int(x["werte"]["verkaeufe"]), *(JA[x[k]] for k, _ in GATES), JA[x["alle"]]] for x in E["gates"]])
    out += [f"**Nachbarn von „{K}“** (Calmar {GANZ}, über Halten: {sum(x['calmar'] > E['calmar_halten'] for x in E['nachbarn'])} von {len(E['nachbarn'])})", ""] + tabelle(["Nachbar", "Calmar"], [[x["name"], z(x["calmar"], 3)] for x in E["nachbarn"]])
    out += [f"**Jahre in %**, „{K}“ / A halb: " + ", ".join(f"{j} {z(x[0], 1, True)} / {z(x[1], 1, True)}" for j, x in E["je_jahr"].items()), ""]
    for n in E["not_aus"]:
        o, v, a = E["not_aus"][n], E["verluste"][n], E["auftraege"][n]
        out += [f"**Not-Aus und Verluste, {n}** (in % des Kontos, Größe aus dem Namen)", ""] + tabelle(
            ["", "10 % unter dem Hoch, wie oft", "tiefster Stand (auch um 9 Uhr)", "schlechtester Tag durch Bitcoin", "bester", "schlechtestes Wochenende durch Bitcoin", "Aufträge in Bitcoin je Jahr"],
            [[k, x["zahl"], f"{z(x['tiefster'], 1)} %", *((f"{z(v[k]['tag'])} % ({v[k]['tag_am']})", f"{z(v[k]['tag_bestes'], 2, True)} %", f"{z(v[k]['wochenende'])} % ({v[k]['wochenende_am']})", z(a[k], 0)) if k in v else ("", "", "", ""))] for k, x in o.items()])
    s = E["startmonate"]
    out += [f"**Startmonate** ({s['zahl']}, Ende immer Dezember 2020), „{K}“: Calmar über Halten {s['halten']}, bei doppelten Kosten {s['halten2']}, A über Halten {s['a_halten']}, Calmar über A {s['calmar_a']}. Bei gleichem Rücksetzer vor A: {s['gegen_a']}, "
            f"Vorsprung {z(s['vorsprung'][0], 3, True)} bis {z(s['vorsprung'][2], 3, True)}, Mitte {z(s['vorsprung'][1], 3, True)}.", ""]
    out += [f"**Handelszeit und Kalender**, Vorsprung vor A, {' / '.join(ZEITEN)}", ""] + tabelle(["", *NAMEN], [[k, *(" / ".join(z(x[n][i], 3, True) for n in ZEITEN) for i in range(len(NAMEN)))] for k, x in E["handelszeit"].items()])
    out += [f"**Gebühr und Kosten**, „{K}“, Vorsprung vor A", ""] + tabelle(["Gebühr im Jahr", "Kosten je Rundreise", *ZEITEN], [[*(f"{z(float(q), 2)} %" for q in k.split("|")), *(z(x[n][KANDIDAT], 3, True) for n in ZEITEN)] for k, x in E["gebuehr"].items()])
    out += ["**Gleichlauf der Wochenrenditen** (1 = immer gemeinsam, 0 = unabhängig): " + ", ".join(f"{n} mit dem Nasdaq {z(x['Nasdaq'])}, mit A {z(x['A'])}" for n, x in E["gleichlauf"].items()) + ".", ""]
    return out


def bloecke(H, B, S, E, P=None, W=None, C=None, W2=None) -> str:
    """Alle Tabellen aus den Ergebnissen, wie sie in den JSON-Dateien stehen."""
    out = [f"Kandidat, vorher festgelegt: {K}", ""]
    if P:
        out += _urteil(urteil(H, B, P, E))
    for f, titel in (("1|0", ""), ("1|zins", ", freies Geld auf beiden Seiten mit Geldmarktzins"), ("2|0", " bei doppelten Kosten"), ("2|zins", " bei doppelten Kosten, freies Geld auf beiden Seiten mit Geldmarktzins")):
        if f in H[GANZ]:
            out += [f"## Ø Monat in % bei gleichem größten Rücksetzer{titel}", "", *_haupt(H, f)]
    out += ["## Größe aus dem Namen: Ø Monat / größter Rücksetzer / Calmar", "", *_groesse(H), "## Wie viel hängt nur am Kursanstieg?", "", *_abschlag(B), *_schwelle(S)]
    if W:
        out += ["## Wenn Bitcoin nur noch wenig steigt oder nur schwankt", "", *_ueberblick(W, W2), *_welten(W)]
    if W2:
        out += ["## Dasselbe, aber Bitcoin schwankt nur noch halb so stark (nachträglich gerechnet)", "", *_welten(W2, False)]
    if P:
        out += ["## Die zwei Proben", "", *_proben(P)]
    if C:
        out += ["## Eichung mit erfundenen Märkten", "", *_eichung(C)]
    return "\n".join([*out, "## Einzelheiten", "", *_einzelheiten(E)])


def text() -> str:
    H, B, S, E, P, W, C, W2 = (protokoll.lade(FAMILIE, n) for n in ("haupt", "abschlag", "schwelle", "einzelheiten", "proben", "welten", "eichung", "welten_ruhig"))
    if not (H and B and S and E):
        raise SystemExit("Noch nichts gerechnet: python -m sim.suche.runde8 rechnen")
    return bloecke(H, B, S, E, P, W, C, W2)
