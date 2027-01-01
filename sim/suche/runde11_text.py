"""Alle Tabellen zu Suche 11 als Markdown: python -m sim.suche.runde11 text

Sie stehen so im Bericht (taktik-suche-11.md). Liest nur die gespeicherten Ergebnisse aus data/suche/dollar_absicherung/ und rechnet nichts neu.
Gibt es erst die Eichung, kommen nur deren Tabellen.
"""
from __future__ import annotations

from sim.suche import protokoll
from sim.suche.runde6_text import mdc, tabelle, z
from sim.suche.runde10_text import proz
from sim.suche.runde11 import FAMILIE, FEST, GRENZE_2, VARIANTEN, name

ETF, LANG = "ETF 2013–2020", "Nasdaq in Euro 1972–2020"
WER = {"Kandidat": "**Kandidat:** A, abgesichert je nach Trend des Euro", "A": "**A unverändert**", "immer abgesichert": "A, immer abgesichert", "immer zur Hälfte": "A, immer zur Hälfte abgesichert",
       "Halten": "Nasdaq halten", "Halten abgesichert": "Nasdaq abgesichert halten"}
MASS = {"gesamt": "Vorsprung über die ganze Zeit", "vorsprung": "Vorsprung im schlechteren Zeitraum", "calmar": "Calmar"}


def _masse(x: dict) -> str:
    return mdc(x["monat"], x["dd"], x["calmar"])


def _ja(x: bool) -> str:
    return "ja" if x else "**nein**"


# ---------------------------------------------------------------------------
# Eichung
def _wissen(E: dict) -> list[str]:
    """Wie oft besteht eine Regel, die für jedes Quartal mit dieser Trefferquote weiß, was besser läuft? Je Maß Probe 1 / Probe 2."""
    return tabelle(["Regel mit Vorwissen, echter Dollarkurs", "Calmar geteilt durch A, 2013–2020 / 1972–2020", "ohne Februar bis April 2020", "Vorsprung im Monat", "alle Gates",
                    *(f"Probe 1 / 2 mit „{m}“" for m in MASS.values())],
                   [[f"{t} Treffer je Quartal", f"{z(x['calmar'][0])} / {z(x['calmar'][1])}", z(x["ohne_corona"]), f"{z(x['vorsprung'], 2, True)} Punkte", proz(x["bedingungen"]["alle Gates"]),
                     *(f"{proz(x['proben'][m]['Probe 1'])} / {proz(x['proben'][m]['Probe 2'])}" for m in MASS)] for t, x in E["vorwissen"].items()])


def _trends(E: dict) -> list[str]:
    """Wie oft besteht der Kandidat in erfundenen Dollarkursen mit eingebauten Trends? Gezählt mit dem gewählten Maß."""
    m = E["mass"]
    return tabelle(["Erfundener Dollarkurs", "Sharpe-Zahl der Regel", "Vorsprung im Monat", "Calmar über A in beiden Zeiten", "alle Gates", "Umgebung", "Probe 1", "Probe 2", "alles zusammen"],
                   [[n, f"{z(x['sharpe'])} ± {z(x['sharpe_streuung'])}", f"{z(x['vorsprung'], 2, True)} Punkte", *(proz(x["bedingungen"][b]) for b in ("Calmar über A", "alle Gates", "Umgebung")),
                     proz(x["proben"][m]["Probe 1"]), proz(x["proben"][m]["Probe 2"]), proz(x["proben"][m]["alles"])]
                    for n, x in sorted(E["trends"].items(), key=lambda y: (y[1]["laenge"] != 252, y[1]["ziel"]))])


def _nutzen(E: dict, N: dict) -> list[str]:
    """Nachtrag: Was brächte die Regel, und was brächte es, stur immer die Hälfte abzusichern?"""
    namen = [n for n, _ in sorted(E["trends"].items(), key=lambda y: (y[1]["laenge"] != 252, y[1]["ziel"]))] + ["echter Dollarkurs"]
    return tabelle(["Vorsprung vor A bei gleicher Schwankung, alle Tage 1972–2020, Punkte im Monat", "Kandidat", "immer zur Hälfte", "Kandidat vor „immer zur Hälfte“"],
                   [[f"**{n}**" if n not in E["trends"] else n, z(N[n]["kandidat"], 2, True), z(N[n]["haelfte"], 2, True), "" if N[n]["besser"] is None else proz(N[n]["besser"])] for n in namen])


def _je_zeitraum(Z: dict) -> list[str]:
    """Nachtrag: beide Proben für jeden Zeitraum für sich."""
    def zeilen(wer, k):
        return [[f"{wer}, falsche Zeit", *(proz(x[k][0]) for x in Z.values())], [f"{wer}, Dollar ohne lange Trends, 4 und 12 Wochen", *(f"{proz(x[k][1])} und {proz(x[k][2])}" for x in Z.values())]]
    return tabelle(["Jeder Zeitraum für sich: So oft wäre der Zufall mindestens so gut", *Z], [["Vorsprung des Kandidaten, Punkte im Monat", *(z(x["vorsprung"], 2, True) for x in Z.values())],
                                                                                            *zeilen("Kandidat", "kandidat"), *zeilen("beste der 20", "beste")])


def _ohne_koennen(E: dict) -> list[str]:
    o, m = E["ohne_koennen"], E["mass"]
    return tabelle(["Welten ohne lange Trends", "Kandidat beim Calmar in beiden Zeiten vor A", "mindestens eine der 20", "mindestens 10 der anderen 19", f"Kandidat beim {MASS[m]} vor A"],
                   [[{"zufall": "4-Wochen-Stücke", "zusatzprobe": "12-Wochen-Stücke"}[a], *(proz(o[a]["calmar"][k]) for k in ("kandidat_vor_a", "eine_der_20_vor_a", "umgebung")), proz(o[a][m]["kandidat_vor_a"])] for a in GRENZE_2])


# ---------------------------------------------------------------------------
# Ergebnis
def _haupt(D: dict) -> list[str]:
    return tabelle(["Ø Monat / größter Rücksetzer / Calmar, in Euro, nach 0,1 % Gebühr für Kauf und Verkauf zusammen", "2013–2020, SXRV.DE", "1972–2020, Nachbau"], [[t, *(_masse(D["orte"][o][n]) for o in (ETF, LANG))] for n, t in WER.items()])


def _bedingungen(D: dict) -> list[str]:
    k, a, g, b, p = D["varianten"][0], D["a"], D["gates"], D["bedingungen"], D["proben"][D["mass"]]

    def zwei(x, y, n=2):
        return " und ".join(f"{z(i, n)} gegen {z(j, n)}" for i, j in zip(x, y))

    def probe(wer):
        return f"{proz(p[wer][1])} und {proz(p[wer][2])}"
    gerissen = [n for n, x in {"Calmar": "calmar", "Rücksetzer": "dd", "Jahre im Plus": "jahre", "Nachbarn": "nachbarn", "doppelte Kosten": "kosten2", "Zahl der Verkäufe": "trades"}.items() if not g["gates"][x]]
    return tabelle(["Vorab verlangt", "Ergebnis", "erfüllt"], [
        ["höherer Calmar als A, 2013–2020 und 1972–2020", zwei([x["calmar"] for x in k["zahlen"]], [x["calmar"] for x in a["zahlen"]]), _ja(b["1 höherer Calmar als A"])],
        ["auch bei doppelten Kosten", zwei(k["doppelt"], a["doppelt"]), _ja(b["1 auch bei doppelten Kosten"])],
        ["mehr Ø Monat als A mit halbem Einsatz, bei gleichem größten Rücksetzer, beide Zeiträume", zwei(k["gleich_tief"], a["gleich_tief"]) + " %", _ja(b["1 mehr Rendite bei gleichem Rücksetzer"])],
        ["alle sechs Gates 2013–2020", f"Calmar {z(g['ergebnis']['calmar'])}, bei doppelten Kosten {z(g['doppelte_kosten']['calmar'])}, Halten {z(g['ziel'])}. " + (f"Gerissen: {', '.join(gerissen)}" if gerissen else "Alle halten"), _ja(b["2 alle Gates"])],
        ["Probe 1, falsche Zeit: höchstens 5 %", f"{proz(p['Kandidat'][0])} (A unverändert {proz(p['A'][0])}, Halten {proz(p['Halten'][0])})", _ja(b["3 Probe 1"])],
        ["Probe 2, Dollar ohne lange Trends, Kandidat: höchstens 1 % (4 Wochen) und 5 % (12 Wochen)", f"{probe('Kandidat')} (A unverändert {probe('A')}, Halten {probe('Halten')})", _ja(b["4 Probe 2"])],
        ["Probe 2 für die beste der 20", probe("beste der 20"), _ja(b["4 Probe 2, beste der 20"])],
        ["mindestens 10 der anderen 19 beim Calmar in beiden Zeiträumen vor A", f"{D['umgebung']} von 19", _ja(b["5 Umgebung"])]])


def _proben(D: dict) -> list[str]:
    zeilen = []
    for m, t in sorted(MASS.items(), key=lambda x: x[0] != D["mass"]):
        for wer in ("Kandidat", "beste der 20", "immer zur Hälfte", "immer abgesichert", "A", "Halten") if m == D["mass"] else ("Kandidat", "beste der 20"):
            zeilen.append([f"{wer}{'' if m == D['mass'] else f', gemessen am {t}'}", *(proz(x) for x in D["proben"][m][wer])])
    return tabelle([f"So oft wäre der Zufall mindestens so gut (Maß: {MASS[D['mass']]})", "Probe 1, falsche Zeit", "Probe 2, 4 Wochen", "Probe 2, 12 Wochen"], zeilen)


def _pflicht(D: dict) -> list[str]:
    o, s, g = D["orte"][ETF], D["startmonate"], D["gates"]
    wer = ("Kandidat", "A", "immer abgesichert", "immer zur Hälfte")
    vier = {"Kandidat": D["varianten"][0], "A": D["a"], **dict(zip(FEST, D["varianten"][len(VARIANTEN):]))}
    return tabelle(["2013–2020, SXRV.DE", "Kandidat", "A", "immer abgesichert", "immer zur Hälfte"], [
        ["Calmar bei doppelten Kosten", *(z(o[w]["doppelt"]["calmar"]) for w in wer)],
        ["Calmar, Handel zum Schluss desselben Tages", *(z(o[w]["schluss"]["calmar"]) for w in wer)],
        ["Calmar, Handel einen Tag später", *(z(o[w]["tag_spaeter"]["calmar"]) for w in wer)],
        ["Calmar, wenn von Februar bis April 2020 dasselbe gilt wie bei A", z(D["ohne_corona"]["kandidat"]["calmar"]), z(D["ohne_corona"]["a"]["calmar"]), "", ""],
        [f"Startmonate mit Calmar über Halten, von {s['zahl']}", s["gate"], s["a_ueber_allen"], "", ""],
        [f"Startmonate mit Calmar über A, von {s['zahl']}", s["ueber_a"], "", "", ""],
        ["Nachbarn mit Calmar über Halten", f"{g['nachbarn_ueber_halten']} von {len(g['nachbarn'])}", "3 von 8", "", ""],                       # A: taktik-suche-1.md
        ["Käufe und Verkäufe im Jahr", *(z(o[w]["orders_jahr"], 0) for w in wer)],
        ["Ø Monat bei gleichem größten Rücksetzer wie A mit halbem Einsatz", *(f"{z(vier[w]['gleich_tief'][0])} %" for w in wer)]])


def _zeiten(D: dict) -> list[str]:
    v, x = D["varianten"], list(D["varianten"][0]["vorsprung"])
    return tabelle(["Vorsprung vor A bei gleicher Schwankung, Punkte im Monat", *x], [[t, *(z(v[i]["vorsprung"][k], 2, True) for k in x)] for t, i in
                                                                                   (("Kandidat", 0), ("immer abgesichert", len(VARIANTEN)), ("immer zur Hälfte", len(VARIANTEN) + 1))]
                   + [["alle 20, Mitte", *(z(sorted(y["vorsprung"][k] for y in v[:len(VARIANTEN)])[len(VARIANTEN) // 2], 2, True) for k in x)]])


def _alle(D: dict) -> list[str]:
    """Je Zelle: Calmar 2013–2020 / 1972–2020 · Vorsprung 1972–2012 / 2013–2020 · Probe 2 mit 4 Wochen."""
    def zelle(v):
        return f"{z(v['zahlen'][0]['calmar'])} / {z(v['zahlen'][1]['calmar'])} · {z(v['vorsprung']['1972–2012'], 2, True)} / {z(v['vorsprung']['2013–2020, ETF'], 2, True)} · {proz(v['probe2']['zufall'])}"
    halb, v = len(VARIANTEN) // 2, D["varianten"]
    return tabelle(["Abgesichert, solange der Euro …", "Kassakurs", "Kurs mit Zins"], [[name(VARIANTEN[i]).rsplit(", ", 1)[0], zelle(v[i]), zelle(v[i + halb])] for i in range(halb)])


def _zerlegt(D: dict) -> list[str]:
    """Woraus besteht der Unterschied zu A? Erst nur umschichten (zweimal derselbe normale ETF), dann das Absichern dazu."""
    a, g, k = ([x["monat"] for x in y] for y in (D["a"]["zahlen"], [x["Kandidat mit zwei gleichen"] for x in D["zwei_gleiche"]], D["varianten"][0]["zahlen"]))
    return tabelle(["Unterschied zwischen Kandidat und A, Punkte im Monat", "2013–2020, SXRV.DE", "1972–2020, Nachbau"], [
        [t, *(z(y - x, 2, True) for x, y in zip(von, bis))] for t, von, bis in (("nur umschichten, zwischen zwei gleichen normalen ETFs", a, g), ("das Absichern dazu", g, k), ("zusammen", a, k))])


def _extra(D: dict) -> list[str]:
    g, e, a, s = D["zwei_gleiche"], D["echter_etf"], D["aufschlag"], D["ab_1975"]
    return tabelle(["Zum Nachschlagen (Ø Monat / größter Rücksetzer / Calmar)", "2013–2020, SXRV.DE", "1972–2020, Nachbau"],
                   [[f"{n}, beide normal: Was ändern Schwelle und Umschichten allein?", *(_masse(x[n]) for x in g)] for n in ("A je zur Hälfte in zwei gleichen", "Kandidat mit zwei gleichen")]
                   + [[f"Kandidat mit Aufschlag {k.replace('.', ',')} statt 0,4 % im Jahr", *(_masse(x) for x in y)] for k, y in a.items()]
                   + [["ab 1975: Kandidat", "", _masse(s["kandidat"])], ["ab 1975: A", "", _masse(s["a"])]]) \
        + tabelle([f"Seit es NQSE.DE gibt ({e['ab']} bis Ende 2020, {e['tage']} Tage)", "mit echten Kursen", "mit dem Modell"], [[n, *(_masse(e[x][n]) for x in ("echt", "modell"))] for n in ("Kandidat", "immer abgesichert", "A")])


def _andere(D: dict) -> list[str]:
    return tabelle(["Dieselbe Regel, ohne Zinsen", "seit", "im Mittel abgesichert", "Calmar", "immer derselbe Anteil", "Vorsprung bis 1994", "ab 1995", "ganze Zeit", "Zufall (falsche Zeit)"],
                   [[n, x["ab"][:4], proz(x["abgesichert"]), z(x["regel"]["calmar"]), z(x["immer_gleich"]["calmar"]), *(z(x["vorsprung"][k], 2, True) for k in ("bis 1994", "ab 1995", "ganz")), proz(x["p"])] for n, x in D["andere"].items()])


def _knapp(D: dict) -> list[str]:
    """Wer alles erfüllt außer Probe 2. Das ist keine offene Spur, aber es gehört gesagt."""
    return tabelle(["Alles erfüllt außer Probe 2", "Calmar 2013–2020 / 1972–2020", "Ø Monat bei gleichem größten Rücksetzer wie A mit halbem Einsatz", "Probe 1", "Probe 2, 4 und 12 Wochen"],
                   [[v["name"], f"{z(v['zahlen'][0]['calmar'])} / {z(v['zahlen'][1]['calmar'])}", f"{z(v['gleich_tief'][0])} und {z(v['gleich_tief'][1])} %", proz(v["probe1"]), " und ".join(proz(x) for x in v["probe2"].values())]
                    for v in D["varianten"][:len(VARIANTEN)] if all(x for n, x in v["erfuellt"].items() if "Probe 2" not in n) and not all(v["erfuellt"].values())]
                   + [["A unverändert", f"{z(D['a']['zahlen'][0]['calmar'])} / {z(D['a']['zahlen'][1]['calmar'])}", f"{z(D['a']['gleich_tief'][0])} und {z(D['a']['gleich_tief'][1])} %", "", ""]])


def _im_dollar(D: dict) -> list[str]:
    return tabelle(["Die Regel allein auf dem Dollar, ohne Nasdaq", *D["trends"]], [["Sharpe-Zahl", *(z(x["echt"]) for x in D["trends"].values())],
                   ["in Welten ohne lange Trends", *(z(x["ohne_trends"]) for x in D["trends"].values())], ["so viele davon sind mindestens so gut", *(proz(x["p"]) for x in D["trends"].values())]])


def _dollar(D: dict) -> list[str]:
    return tabelle(["Was vom Dollar kommt (A unverändert)", *D["dollar"]], [[t, *(f(x) for x in D["dollar"].values())] for t, f in (
        ("Anteil am Gewinn", lambda x: f"{z(100 * x['gewinn'], 0)} %"), ("Punkte im Monat", lambda x: z(x["punkte_im_monat"], 2, True)), ("Anteil an der Schwankung", lambda x: f"{z(100 * x['schwankung'], 0)} %"))])


def text() -> str:
    E, L, D, N = (protokoll.lade(FAMILIE, x) for x in ("eichen", "lernen", "pruefen", "nachtrag"))
    if not E:
        raise SystemExit("Erst `eichen`, dann gibt es Tabellen.")
    teile = [_wissen(E), _trends(E), _ohne_koennen(E)] if E["mass"] else [_wissen(E)]
    if L and D:
        teile = [_haupt(D), _bedingungen(D), _proben(D), _zeiten(D), _pflicht(D), _alle(D), _knapp(D), _im_dollar(D), _andere(D), _dollar(D), _zerlegt(D), _extra(D)] + ([_je_zeitraum(N["je_zeitraum"]), _nutzen(E, N["nutzen"])] if N else []) + teile
    return "\n".join(x for t in teile for x in t)
