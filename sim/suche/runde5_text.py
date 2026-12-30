"""Tabellen für gemeinsam/wissen/taktik-suche-5.md aus den Ergebnissen von runde5.py (python -m sim.suche.runde5 text)."""
from __future__ import annotations

from sim.suche.bericht import z
from sim.suche.faktor import VARIANTEN

PERIODEN = {"lernen": "Lernen (bis 2012)", "pruefen": "Prüfen 2013–2020", "lang": "lange Zeit bis 2020"}
NAMEN = {"variante": "A auf der Variante", "a_markt": "A auf dem Gesamtmarkt", "halten_faktor": "Faktor halten", "halten_markt": "Gesamtmarkt halten"}
GATES = {"calmar": "Calmar besser als Halten", "dd": "Rücksetzer höchstens 20 %", "jahre": "60 % der Jahre im Plus", "nachbarn": "Nachbarn ≥ 70 %",
         "kosten2": "doppelte Kosten besser als Halten", "trades": "mindestens 30 Verkäufe"}


def _k(k: dict) -> str:
    return f"{z(k['monat'])} % / {z(k['dd'], 1)} % / {z(k['calmar'])}"


def _name(v) -> str:
    b, s = VARIANTEN[int(v)]
    return f"{b}, Signal {'vom Basiswert' if s == 'selbst' else 'vom Gesamtmarkt'}"


def text(H: dict, C: dict, P: dict | None, E: dict, S: dict, F: dict | None = None) -> str:
    T, out = H["tabelle"], []
    k = H["kandidat"]
    out.append("### Je Zeitraum, ohne Zins (Ø Monat / größter Rücksetzer / Calmar)\n")
    for p, titel in PERIODEN.items():
        out.append(f"**{titel}**\n\n| Variante | Tage | A auf der Variante | A auf dem Gesamtmarkt (A unverändert) | Faktor halten | Gesamtmarkt halten |\n|---|---|---|---|---|---|")
        for v in range(len(VARIANTEN)):
            b = VARIANTEN[v][0]
            x = T[str(v)][f"{p}|False"]
            von, bis = H["zeiten"][b][p]
            fett = "**" if str(v) == str(k) else ""
            out.append(f"| {fett}{_name(v)}{fett} | {von[:4]}–{bis[:4]} | {fett}{_k(x['variante'])}{fett} | {_k(x['a_markt'])} | {_k(x['halten_faktor'])} | {_k(x['halten_markt'])} |")
        out.append("")
    out.append("### Mit Zins auf freies Geld (US-Geldmarkt, beide Seiten), Calmar\n\n| Variante | Lernen: Variante / A auf dem Markt | Prüfen: Variante / A auf dem Markt | lange Zeit: Variante / A auf dem Markt |\n|---|---|---|---|")
    for v in range(len(VARIANTEN)):
        out.append(f"| {_name(v)} | " + " | ".join(f"{z(T[str(v)][f'{p}|True']['variante']['calmar'])} / {z(T[str(v)][f'{p}|True']['a_markt']['calmar'])}" for p in PERIODEN) + " |")
    out.append("\n### Vorsprung vor A auf dem Gesamtmarkt (Calmar-Punkte)\n\n| Variante | Lernen, ohne Zins | Prüfen, ohne Zins | Lernen, mit Zins | Prüfen, mit Zins | zählt? |\n|---|---|---|---|---|---|")
    x = H["vorsprung"]
    for v in range(len(VARIANTEN)):
        w = [x[0][v][0], x[0][v][1], x[1][v][0], x[1][v][1]]
        out.append(f"| {_name(v)} | " + " | ".join(f"{'+' if a > 0 else ''}{z(a, 3)}" for a in w) + f" | {'ja' if min(w) > 0 else 'nein'} |")
    out.append("\n### Gates 2013–2020 (ohne Zins)\n\n| Variante | " + " | ".join(GATES.values()) + " | alle | auch besser als A auf dem Nasdaq-100 |\n|---|" + "---|" * (len(GATES) + 2))
    for v in range(len(VARIANTEN)):
        g = H["gates"][str(v)]
        w = g["wert"]
        zellen = [f"{'ja' if g['tor']['calmar'] else 'nein'} ({z(w['calmar'])} gegen {z(max(w['halten_faktor'], w['halten_markt']))})",
                  f"{'ja' if g['tor']['dd'] else 'nein'} ({z(w['dd'], 1)} %)", f"{'ja' if g['tor']['jahre'] else 'nein'} ({z(100 * w['jahre_plus'], 0)} %)",
                  f"{'ja' if g['tor']['nachbarn'] else 'nein'} (schlechtester {z(min(w['nachbarn']))}, über Halten {w['nachbarn_ueber_halten']:.0f} von 8)",
                  f"{'ja' if g['tor']['kosten2'] else 'nein'} ({z(w['calmar2'])})", f"{'ja' if g['tor']['trades'] else 'nein'} ({w['verkaeufe']:.0f})"]
        out.append(f"| {_name(v)} | " + " | ".join(zellen) + f" | {'ja' if g['alle'] else 'nein'} | {'ja' if g['ueber_nasdaq'] else 'nein'} |")
    n = H["nasdaq"]
    out.append(f"\n### A auf dem Nasdaq-100 (QQQ, Dollar, mit Dividenden)\n\n| Zeitraum | ohne Zins | mit Zins | Halten |\n|---|---|---|---|")
    for p, (von, bis) in H["nasdaq_zeiten"].items():
        out.append(f"| {von[:4]}–{bis[:4]} | {_k(n[p]['False'])} | {_k(n[p]['True'])} | {_k(H['nasdaq_halten'][p])} |")
    out.append("\nDie Varianten über dieselben Tage seit QQQ (2000–2020, ohne Zins):\n\n| Variante | A auf der Variante | A auf dem Gesamtmarkt |\n|---|---|---|")
    for v in range(len(VARIANTEN)):
        t = T[str(v)]["nasdaq_lang|False"]
        out.append(f"| {_name(v)} | {_k(t['variante'])} | {_k(t['a_markt'])} |")
    # Eichung
    out.append(f"\n### Eichung: Findet die Probe einen erfundenen Faktor mit Aufschlag?\n\nSchwelle (95 % der erfundenen Faktoren ohne Aufschlag, je {C['n0']} Ziehungen mit 4 und 12 Wochen): "
               f"ohne Zins {z(C['marke']['ohne Zins'], 3)}, mit Zins {z(C['marke']['mit Zins'], 3)} Calmar-Punkte. Je Stufe {C['n1']} erfundene Faktoren (12-Wochen-Stücke).\n")
    out.append("| Aufschlag im Jahr | Probe bestanden (ohne / mit Zins / beide) | alle Gates | Probe und Gates | dazu besser als A (Markt und Nasdaq) | Vorsprung Prüfen, Mitte | Vorsprung Lernen, Mitte |\n|---|---|---|---|---|---|---|")
    for a, s in C["stufen"].items():
        out.append(f"| {a} % | {z(100 * s['probe_ohne'], 0)} / {z(100 * s['probe_mit'], 0)} / {z(100 * s['probe'], 0)} % | {z(100 * s['gates'], 0)} % | {z(100 * s['probe_und_gates'], 0)} % | "
                   f"{z(100 * s['alles'], 0)} % | {z(s['vorsprung_pruefen'], 2)} | {z(s['vorsprung_lernen'], 2)} |")
    a, af = H["aufschlag"], H["aufschlag_fest"]
    out.append(f"\nAufschlag der echten Faktoren (brutto, vor Gebühr, % im Jahr), gemessen wie in der Eichung (Beta je Jahr): Momentum {z(a['mom']['ganz'])} (bis 2012 {z(a['mom']['bis 2012'])}, "
               f"2013–2020 {z(a['mom']['2013–2020'])}), Qualität {z(a['qual']['ganz'])} (bis 2012 {z(a['qual']['bis 2012'])}, 2013–2020 {z(a['qual']['2013–2020'])}). "
               f"Mit einem Beta für die ganze Zeit: Momentum {z(af['mom']['ganz'])} (2013–2020 {z(af['mom']['2013–2020'])}), Qualität {z(af['qual']['ganz'])} (2013–2020 {z(af['qual']['2013–2020'])}).")
    g = H["gleichlauf"]
    out.append(f"\nGleichlauf (Beta je Jahr, Mitte und Spanne): Momentum {z(g['mom']['beta_mitte'])} ({z(g['mom']['beta_min'])} bis {z(g['mom']['beta_max'])}), Restschwankung {z(g['mom']['rest_schwankung'], 1)} % im Jahr; "
               f"Qualität {z(g['qual']['beta_mitte'])} ({z(g['qual']['beta_min'])} bis {z(g['qual']['beta_max'])}), Restschwankung {z(g['qual']['rest_schwankung'], 1)} %.")
    # Probe
    if P:
        out.append("\n### Probe: erfundene Faktoren ohne Aufschlag\n\n| Stücke | Zins | echter Wert | Anteil der erfundenen, die mindestens so gut sind (p) | Mitte der erfundenen | 95-%-Schwelle | erfundene mit einer Variante vorn in beiden Zeiträumen |\n|---|---|---|---|---|---|---|")
        for s in ("4 Wochen", "12 Wochen"):
            for zi in ("ohne Zins", "mit Zins"):
                q = P[s][zi]
                out.append(f"| {s} | {zi} | {z(q['echt'], 3)} | **{z(100 * q['p'], 1)} %** | {z(q['mitte'], 3)} | {z(q['p95'], 3)} | {z(100 * q['vorn_in_beiden'], 0)} % |")
        if F:
            out.append(f"\nNur zur Information, nicht angemeldet: mit einem Beta für die ganze Zeit ({F['4 Wochen']['ohne Zins']['n']} Ziehungen je Stücklänge) "
                       + ", ".join(f"{s} {zi} p {z(100 * F[s][zi]['p'], 1)} %" for s in ("4 Wochen", "12 Wochen") for zi in ("ohne Zins", "mit Zins")) + ".")
    # Siegel
    out.append("\n### Bedingung für das Siegel\n\n| Bedingung | erfüllt? |\n|---|---|")
    for b, n_ in (("kandidat", "Es gibt einen Kandidaten (vorn in beiden Zeiträumen, mit und ohne Zins)"), ("gates", "alle sechs Gates 2013–2020"), ("probe", "Probe bei beiden Stücklängen und beiden Zinsannahmen"),
                  ("besser_als_a_markt", "höherer Calmar als A auf dem Gesamtmarkt, 2013–2020 und lange Zeit"), ("besser_als_a_nasdaq", "höherer Calmar als A auf dem Nasdaq-100, 2013–2020 und 2000–2020")):
        if b in S:
            out.append(f"| {n_} | {'ja' if S[b] else '**nein**'} |")
    out.append(f"| **Siegel öffnen** | **{'ja' if S['darf'] else 'nein'}** |")
    # Pflichtangaben
    pf = H["pflicht"]
    out.append(f"\n### Pflichtangaben für „{_name(pf['variante'])}“ (2013–2020, ohne Zins)\n\n- Startmonate, in denen das Calmar-Gate hält: {pf['startmonate'][0]} von {pf['startmonate'][1]}.\n"
               f"- Nachbarn über Halten: {H['gates'][str(pf['variante'])]['wert']['nachbarn_ueber_halten']:.0f} von 8.\n\n| Handel | Ø Monat / Rücksetzer / Calmar |\n|---|---|")
    for n_, kz in pf["handelszeit"].items():
        out.append(f"| {n_} | {_k(kz)} |")
    # Krisen
    kr = H["krisen"]
    namen = list(next(iter(kr.values())).keys()) if kr else []
    alle = sorted({c for v in kr.values() for c in v}, key=lambda c: [x for x in kr["Gesamtmarkt halten"]].index(c) if c in kr["Gesamtmarkt halten"] else 99)
    out.append("\n### Große Einbrüche: größter Verlust im Zeitraum (durchlaufende Konten, ohne Zins)\n\n| | " + " | ".join(alle) + " |\n|---|" + "---|" * len(alle))
    for n_, v in kr.items():
        out.append(f"| {n_} | " + " | ".join(f"{z(v[c], 0)} %" if c in v else "–" for c in alle) + " |")
    # Jahre
    j = H["jahre"]
    jahre = sorted(next(iter(j.values())).keys())
    out.append("\n### Kalenderjahre 2013–2020 (ohne Zins)\n\n| | " + " | ".join(jahre) + " |\n|---|" + "---|" * len(jahre))
    for n_, v in j.items():
        out.append(f"| {n_} | " + " | ".join(f"{z(v[y], 1)}" for y in jahre) + " |")
    # ETF
    out.append("\n### Echte Faktor-ETFs in Euro, nur zur Ansicht (bis 2020-12-30, Ø Monat / Rücksetzer / Calmar)\n\n| ETF | | ab | A auf dem ETF | ETF halten | A auf dem breiten ETF | breiten ETF halten |\n|---|---|---|---|---|---|---|")
    for x_, e in E.items():
        out.append(f"| {x_} | {e['name']} | {e['von'][:7]} | {_k(e['a'])} | {_k(e['halten'])} | {_k(e['a_breit'])} ({e['breit']}) | {_k(e['halten_breit'])} |")
    return "\n".join(out)
