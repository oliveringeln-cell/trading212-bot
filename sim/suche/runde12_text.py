"""Alle Tabellen zu Suche 12 als Markdown: python -m sim.suche.runde12 text

Sie stehen so im Bericht (taktik-suche-12.md). Liest nur die gespeicherten Ergebnisse aus data/suche/erholung_auf_a/ und rechnet nichts neu.
"""
from __future__ import annotations

from sim.suche import protokoll
from sim.suche.runde6_text import mdc, tabelle, z
from sim.suche.runde10_text import MAERKTE, proz
from sim.suche.runde12 import AMPELN, BEDINGUNGEN, FAMILIE, IMMER, P, VARIANTEN, WISSEN, ZEHN, ZU_A, name, ohne_ampel

ETF, LANG = "ETF 2013–2020", "Nasdaq in Euro 1972–2020"
AMPELNAME = {"D": "über dem 20-Tage-Schnitt", "H": "20-Tage-Hoch", "T": "8 % über dem Tief", "immer": "ohne Ampel"}
LANGE = ("1929–1932", "1973/74", "2000–2003", "2007–2009")
GROSS = ("1929", "1937", "1973", "1987", "1990-08", "1998", "2000", "2008", "2011", "2015", "2018", "2020-03")          # Einbrüche, die einzeln in den Bericht kommen


def _bedingungen(L: dict, D: dict) -> list[str]:
    k = L["kandidat"]
    a, b, g, o = L["varianten"][k], D["varianten"][k], D["gates"]["Kandidat"], D["orte"]
    ja = ["ja" if x else "**nein**" for x in D["bedingungen"].values()]
    gegen = lambda n: f"{z(o[n]['Kandidat']['calmar'], 3)} gegen {z(o[n]['A']['calmar'], 3)}, bei doppelten Kosten {z(o[n]['Kandidat']['doppelt']['calmar'], 3)} gegen {z(o[n]['A']['doppelt']['calmar'], 3)}"
    return tabelle(["Vorab verlangt", "Ergebnis", "erfüllt"], [
        ["1. bis 2012 Vorsprung vor A in beiden Hälften der Zeit und in mindestens 7 von 10 Märkten", f"{z(a['haelften'][0], 3, True)} und {z(a['haelften'][1], 3, True)} Punkte im Monat, {a['maerkte_plus']} von 10 "
         f"(das schaffen {proz(L['breit_zufall'])} der Würfel-Suchen)", ja[0]],
        ["2. Probe 1, bis 2012: höchstens 5 % der Würfel-Suchen so gut", f"{proz(L['probe1'])} (A unverändert {proz(L['probe1_a'])}, Halten {proz(L['probe1_halten'])})", ja[1]],
        ["2. Probe 2, bis 2012 und 2013–2020: höchstens 5 %", f"{proz(D['probe2'])} (A unverändert {proz(D['probe2_a'])}, Halten {proz(D['probe2_halten'])})", ja[2]],
        ["3. kein Einbruch trägt es allein", f"bis 2012 ohne den besten Einbruch {z(a['ohne_besten_einbruch'], 3, True)}. 2013–2020 ohne Februar bis Juni 2020 {z(b['ohne_corona'], 3, True)}, "
         f"die mittlere Würfel-Ampel {z(b['zufall_mitte_ohne_corona'], 3, True)}", ja[3]],
        ["4. alle sechs Gates 2013–2020", f"Calmar {z(g['ergebnis']['calmar'], 3)}, bei doppelten Kosten {z(g['doppelte_kosten']['calmar'], 3)} (Halten {z(g['massstab']['halten']['calmar'], 3)}), Rücksetzer "
         f"{z(g['ergebnis']['dd'], 1)} %, schwächster Nachbar bei {proz(g['nachbar_min'])}", ja[4]],
        ["5. höherer Calmar als A, auch bei doppelten Kosten", f"ETF {gegen(ETF)}. 1972–2020 {gegen(LANG)}. ETF, wenn von Februar bis Juni 2020 A gilt: {z(D['wie_a']['Kandidat']['Februar bis Juni 2020']['calmar'], 3)}", ja[5]]])


def _haupt(L: dict, D: dict) -> list[str]:
    def x(o, n):
        k = D["orte"][o][n]
        return mdc(k["monat"], k["dd"], k["calmar"])
    wer = {"Kandidat": f"**Kandidat:** {name(VARIANTEN[L['kandidat']])}", "ohne Ampel": f"zum Vergleich: {name(ohne_ampel(VARIANTEN[L['kandidat']]))}", "A": "**A unverändert**", "Halten": "Nasdaq halten"}
    return tabelle(["Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten", "2013–2020, SXRV.DE", "1972–2020, Nachbau"], [[t, x(ETF, n), x(LANG, n)] for n, t in wer.items()])


def _pflicht(D: dict) -> list[str]:
    o, g, s, n, w = D["orte"][ETF], D["gates"], D["startmonate"], D["nachbarn"], ("Kandidat", "ohne Ampel", "A", "Halten")

    def calmar(x):
        return [z(o[i][x]["calmar"], 3) if x in o[i] else "" for i in w]

    def zins(i):
        x = D["zins"]
        return f"{z(x[i]['calmar'])} / {z(x[i + ', mit Zins']['calmar'])}" if i in x else ""
    return tabelle(["2013–2020, SXRV.DE", "Kandidat", "ohne Ampel", "A", "Halten"], [
        ["Calmar", *(z(o[i]["calmar"], 3) for i in w)],
        ["Calmar bei doppelten Kosten", *calmar("doppelt")],
        ["Calmar, Handel zum Schluss desselben Tages", *calmar("schluss")],
        ["Calmar, Handel einen Tag später", *calmar("tag_spaeter")],
        *([f"Calmar, wenn {t[0].lower() + t[1:] if t[0] != 'F' else 'von ' + t} A gilt", *(z(D["wie_a"][i][t]["calmar"], 3) for i in w[:2]), z(o["A"]["calmar"], 3), ""] for t in D["wie_a"]["Kandidat"]),
        ["Startmonate mit Calmar über Halten, von 85", *(s[i]["gate"] for i in w[:3]), ""],
        ["Startmonate mit Calmar über A, von 85", *(s[i]["ueber_a"] for i in w[:2]), "", ""],
        ["Nachbarn mit Calmar über Halten", *(f"{n[i]['ueber_halten']:.0f} von {n[i]['zahl']}" for i in g), "3 von 8", ""],                   # A: taktik-suche-1.md
        ["Käufe und Verkäufe im Jahr", *(z(o[i]["orders_jahr"], 0) for i in w[:3]), "0"],
        ["Ø Monat bei gleichem größten Rücksetzer (−8,1 %)", *(f"{z(o[i]['gleich_tief']['monat'])} %" for i in w)],
        ["US-Gesamtmarkt 1927–2020: Calmar ohne / mit Zins auf freies Geld", *map(zins, w)]])


def _krisen(D: dict) -> list[str]:
    zeilen = []
    for ort, x in D["krisen"].items():
        for titel, y in x.items():
            zeilen.append([f"{titel}{' (lang)' if titel in LANGE else ''}, {ort.split(' 19')[0].split(' 20')[0]}", *(f"{z(y[n][0], 1, True)} % / {z(y[n][1], 1)} %" for n in ("Kandidat", "A", "Halten")), f"{z(y['Kandidat'][0] - y['A'][0], 1, True)}"])
    return tabelle(["Ergebnis / größter Rücksetzer", "Kandidat", "A", "Halten", "Kandidat minus A, Punkte"], zeilen)


def _eingriffe(D: dict) -> list[str]:
    """Jeder Wiedereinstieg beim ETF, dann die Bilanz aller. Hat einer wegen der Schwelle nichts gehandelt, steht er auf null und zählt auf keiner Seite."""
    x, summe = D["eingriffe"], lambda je: (len(je), sum(p > 1e-9 for *_, p in je), sum(p < -1e-9 for *_, p in je))
    orte = {"ETF 2013–2020": x[ETF]["je"], "Nasdaq in Euro 1972–2020": x[LANG]["je"], "zehn Märkte zusammen, bis 2020": [y for m in MAERKTE for y in x[m]["je"]]}
    return tabelle(["Wiedereinstieg beim ETF", "Handelstage", "Prozentpunkte mehr als A"], [[f"{t[8:10]}.{t[5:7]}.{t[:4]}", n, z(p, 1, True)] for t, n, p in x[ETF]["je"]]) + tabelle(
        ["Wiedereinstiege", "Zahl", "brachten mehr als A", "brachten weniger"], [[n, *(f"{v:,}".replace(",", ".") for v in summe(je))] for n, je in orte.items()])


def _einbrueche(L: dict, D: dict) -> list[str]:
    """Die großen unabhängigen Einbrüche: Prozentpunkte mehr als A, Mittel der Märkte. Gerechnet sind Februar bis Juni 2020 und der Rest jenes Einbruchs getrennt, hier steht beides zusammen."""
    n = len(D["einbrueche"])
    a, b = list(D["varianten"][L["kandidat"]]["einbrueche"]), list(D["ohne_ampel"]["einbrueche"])
    for x in (a, b):
        x[n - 2] += x[n - 1] if D["einbrueche"][n - 2][1] > D["einbrueche"][n - 1][0] else 0
    zeilen = [[f"{von[:7]} bis {bis[:7]}", z(a[i], 1, True), z(b[i], 1, True)] for i, (von, bis) in enumerate(D["einbrueche"][:-1]) if von.startswith(GROSS)]
    zeilen = [[x[0].replace("2020-03 bis", "2020-02 bis"), *x[1:]] for x in zeilen]                # der letzte Einbruch beginnt im März, der Februar zählt hier aber schon mit
    zeilen.append(["davon Februar bis Juni 2020", z(a[n - 1], 1, True), z(b[n - 1], 1, True)])
    return tabelle(["Einbruch (mehr als ein Drittel der Märkte in der Phase)", "Kandidat", "ohne Ampel"], zeilen)


def _maerkte(L: dict, D: dict) -> list[str]:
    k = L["kandidat"]
    reihen = {"bis 2012": L["varianten"][k]["maerkte"], "2013–2020": D["varianten"][k]["maerkte_neu"]}
    return tabelle(["Vorsprung vor A bei gleicher Schwankung, Punkte im Monat", *MAERKTE.values(), "zehn US-Branchen"],
                   [[t, *(z(x[m], 2, True) for m in MAERKTE), z(sum(list(x.values())[ZEHN:]) / (len(x) - ZEHN), 2, True)] for t, x in reihen.items()])


def _je_markt(D: dict) -> list[str]:
    x = D["je_markt"]
    return tabelle(["Ø Monat / größter Rücksetzer / Calmar, ganze Zeit bis 2020", "Kandidat", "A"], [[MAERKTE[m], *(mdc(y[n]["monat"], y[n]["dd"], y[n]["calmar"]) for n in ("Kandidat", "A"))] for m, y in x.items()])


def _mehr_halten(L: dict, D: dict) -> list[str]:
    """Der Kern in einer Tabelle: Was bringt mehr Halten im Einbruch, was davon kommt von der Ampel?"""
    a, b, o = L["varianten"][L["kandidat"]], D["varianten"][L["kandidat"]], D["ohne_ampel"]
    return tabelle(["Vorsprung vor A bei gleicher Schwankung, Punkte im Monat, Mittel der Märkte", "bis 2012", "2013–2020"], [
        ["Kandidat", z(a["vorsprung"], 3, True), z(b["ab2013"], 3, True)],
        ["Kandidat mit gewürfelter Ampel, der mittlere von 2.000", z(a["zufall_mitte"], 3, True), z(b["zufall_mitte"], 3, True)],
        ["Kandidat ohne Ampel", z(o["bis2012"], 3, True), z(o["ab2013"], 3, True)],
        ["So viele gewürfelte waren mindestens so gut wie die echte", proz(a["p_allein"]), proz(b["p_neu"])]])


def _ampeln(L: dict, D: dict) -> list[str]:
    return tabelle(["Der Markt stieg am Tag nach Grün mehr als am Tag nach Rot, Punkte im Jahr", "bis 2012", "Würfel-Ampel", "Zufall", "2013–2020", "Würfel-Ampel", "Zufall"],
                   [[AMPELNAME[a], *(y for x in (L, D) for e in [x["abstand"][a]] for y in (z(e["wert"], 0, True), z(e["zufall_mitte"], 0, True), proz(e["p"])))] for a in AMPELN])


def _alle(L: dict, D: dict) -> list[str]:
    """Je Zelle: Vorsprung bis 2012 / 2013–2020 · Calmar 2013–2020 / 1972–2020. Unten die Fassungen ohne Ampel, nicht wählbar."""
    def feld(alt, neu, calmar):
        return f"{z(alt, 3, True)} / {z(neu, 3, True)} · {z(calmar[0])} / {z(calmar[1])}"

    def platz(p):
        return p["ampel"], p["tiefe"], p["drittel"], p["bremse"]
    zelle = {platz(p): feld(a["vorsprung"], b["ab2013"], b["calmar"]) for p, a, b in zip(P + [t["erholung_a"] for t in IMMER], L["varianten"], D["varianten"])}
    zelle[platz(ohne_ampel(VARIANTEN[L["kandidat"]])["erholung_a"])] = feld(D["ohne_ampel"]["bis2012"], D["ohne_ampel"]["ab2013"], [D["orte"][o]["ohne Ampel"]["calmar"] for o in (ETF, LANG)])
    spalten = [(1, False), (2, False), (2, True), (3, True)]
    return tabelle(["Ampel und Tiefe", "ein Drittel", "zwei Drittel", "zwei Drittel mit Bremse", "drei Drittel mit Bremse"],
                   [[f"{AMPELNAME[s]}, ab {t} %", *(zelle.get((s, t, *x), "") for x in spalten)] for s in AMPELNAME for t in (10, 15, 20)])


def _eichung(E: dict, F: dict) -> list[str]:
    def teil(v):
        return "alle" if v == 1 else "keine" if v == 0 else proz(v)
    zeilen = []
    for n, x in E["stufen"].items():
        w, _, blind = n.partition(", ")
        titel = "Würfel-Ampel, weiß nichts" if w == "gewürfelt" else f"weiß {z(100 * float(w), 1 if float(w) < 0.05 else 0)} %" + (", erst zehn Tage nach dem Tief" if blind else "")
        b = list(x["bestehen"].values())
        zeilen.append([titel, " / ".join(z(v, 3, True) for v in x["vorsprung"]), *map(teil, (*b[:WISSEN], x["weiss_etwas"], x["lohnt_sich"], x["alles"]))])
    a = tabelle(["Erfundene Ampel", "Vorsprung bis 2012 / 2013–2020", "1 breit", "Probe 1", "Probe 2", "3 kein Einbruch allein", "1 bis 3 zusammen", "4 und 5 zusammen", "alles"], zeilen)
    return a + tabelle(["Zufallsmärkte, in denen es nichts zu finden gibt", "Zahl", *(b.replace("2 ", "") for b in BEDINGUNGEN[:WISSEN]), "1 bis 3 zusammen"],
                       [[f"Stücke von {n}", x["zahl"], *map(teil, x["bestehen"].values()), teil(x["weiss_etwas"])] for n, x in F.items()])


def _wuerfel_ueber_a(D: dict, k: int) -> list[str]:
    w = D["wuerfel_nasdaq"]
    return tabelle(["So viele Würfel-Ampeln hätten mit dieser Variante einen höheren Calmar als A", "Anteil"], [[t, proz(v)] for t, v in zip(ZU_A, D["varianten"][k]["zufall_ueber_a"])] + [
        ["alle fünf und alle Gates (Bedingung 4 und 5)", proz(w["besser"])],
        [f"mindestens eine der 24 Varianten schafft das (echt: {w['besser_echt']}, im Mittel {z(w['besser_zahl'], 1)})", proz(w["besser_eine_der_24"])],
        ["beim ETF und in der langen Zeit zugleich so weit vorn wie der Kandidat", proz(w["so_gut"])],
        ["mindestens eine der 24 Varianten schafft das", proz(w["so_gut_eine_der_24"])]])


def text() -> str:
    E, F, L, D = (protokoll.lade(FAMILIE, x) for x in ("eichen", "fehlalarm", "lernen", "pruefen"))
    if not (E and F and L and D):
        raise SystemExit("Erst `eichen`, `fehlalarm`, `lernen` und `pruefen`, dann gibt es Tabellen.")
    teile = [_haupt(L, D), _krisen(D), _eingriffe(D), _bedingungen(L, D), _pflicht(D), _mehr_halten(L, D), _ampeln(L, D), _einbrueche(L, D), _maerkte(L, D), _je_markt(D), _alle(L, D), _wuerfel_ueber_a(D, L["kandidat"]), _eichung(E, F)]
    return "\n".join(x for t in teile for x in t)
