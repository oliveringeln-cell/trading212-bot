"""Bericht zu einer Familie als Markdown-Text, aus den gespeicherten Ergebnissen und (bis 2020) frisch gerechnet."""
from __future__ import annotations

from sim.suche import daten, protokoll, pruefung, rechner, siegel
from sim.suche.bausteine import aus_json, gewichte, kurz, schwelle
from sim.suche.welten import Korb, anleger_de, anleger_us, einzelmarkt

GATE_NAMEN = {"calmar": "Calmar besser als Halten", "dd": "Rücksetzer höchstens 20 %", "jahre": "60 % der Jahre im Plus",
              "nachbarn": "Nachbarn mindestens 70 %", "kosten2": "auch bei doppelten Kosten besser", "trades": "genug Trades"}


def z(x, n=2) -> str:
    """Zahl mit deutschem Komma."""
    return "–" if x is None else f"{x:.{n}f}".replace("-", "−").replace(".", ",")


KOPF = ("| | Ø Monat | Rücksetzer | Calmar | Sharpe | Jahre im Plus | schlechteste 12 Monate | 12 Monate, Mitte | 12 Monate ≥ 12,7 % | "
        "längste Zeit unter dem Hoch | Umsatz pro Jahr | Verkäufe |\n|---|---|---|---|---|---|---|---|---|---|---|---|")


def zeile(name: str, k: dict) -> str:
    return (f"| {name} | {z(k['monat'])} % | {z(k['dd'], 1)} % | {z(k['calmar'])} | {z(k['sharpe'])} | {z(100 * k['jahre_plus'], 0)} % | "
            f"{z(k['schlecht12'], 1)} % | {z(k['mitte12'], 1)} % | {z(None if k['ziel12'] is None else 100 * k['ziel12'], 0)} % | "
            f"{z(k['unter_hoch_monate'], 0)} Monate | {z(k.get('umsatz_jahr'), 1)}x | {k.get('verkaeufe', '–')} |")


def _tafel(titel: str, v: dict) -> list[str]:
    tor, x = v["gates"], v["zusatz"]
    t = [f"\n**{titel}** (bis {v['bis']})\n", KOPF, zeile("Taktik", tor["ergebnis"]), zeile("Taktik, doppelte Kosten", tor["doppelte_kosten"]),
         zeile("H1", v["h1"]), zeile("Halten Nasdaq-ETF", v["halten"])]
    if v["mischung"]:
        t.append(zeile("feste Mischung", v["mischung"]))
    t += [zeile("Taktik, Einsatz 50 %", x["einsatz_50"]),
          zeile(f"Taktik mit Kill-Switch 10 % ({len(x['notbremse']['notbremse'])}x ausgelöst)", x["notbremse"]),
          zeile(f"Einsatz 50 % mit Kill-Switch ({len(x['notbremse_50']['notbremse'])}x)", x["notbremse_50"])]
    t.append("\nGates: " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in tor["gates"].items())
             + f". Schwächster Nachbar: {z(None if tor['nachbar_min'] is None else 100 * tor['nachbar_min'], 0)} % des Calmar.")
    t.append(f"Im Mittel investiert: {z(100 * x['investiert'], 0)} %. Depot am letzten Tag: "
             + (", ".join(f"{r} {z(100 * w, 0)} %" for r, w in x["heute"].items() if w) or "alles bar") + ".")
    return t


def _paare(titel: str, d: dict) -> list[str]:
    t = [f"\n**{titel}**\n", "| Markt | Taktik Jahr | Taktik Rücksetzer | Taktik Calmar | Halten Jahr | Halten Rücksetzer | Halten Calmar |",
         "|---|---|---|---|---|---|---|"]
    for n, p in d.items():
        a, b = p["taktik"], p["halten"]
        t.append(f"| {n} | {z(a['jahr'], 1)} % | {z(a['dd'], 1)} % | {z(a['calmar'])} | {z(b['jahr'], 1)} % | {z(b['dd'], 1)} % | {z(b['calmar'])} |")
    return t


ABSCHNITTE = [("1963–1981, Zinsen steigen", "1963-04-01", "1981-12-31"), ("1972–1981, Zinsen steigen", "1972-06-01", "1981-12-31"),
              ("1982–1999", "1982-01-01", "1999-12-31"), ("2000–2012", "2000-01-01", "2012-12-31"), ("2013–2020", "2013-01-01", "2020-12-31")]
KORB_ARTEN = [("alle Anlagen", ()), ("ohne Anleihen", ("anleihen",)), ("ohne Gold", ("gold",)), ("nur Aktien und Geldmarkt", ("anleihen", "gold"))]
EIN_MARKT = [("nur Nasdaq", ("sp500", "dax", "gold", "anleihen")), ("nur S&P 500", ("nasdaq", "dax", "gold", "anleihen"))]


def langzeit(f, taktik: dict, R: dict) -> dict:
    """Lange Rechnung aus Indexdaten, mit und ohne die Lieblinge der letzten Jahrzehnte (Anleihen, Gold)."""
    out = {}
    for w, geld in ((anleger_de(R), "Euro"), (anleger_us(R), "Dollar")):
        for name, ohne in KORB_ARTEN if f.mischung else EIN_MARKT:
            k = Korb(w, ohne=ohne)
            for titel, von, bis in ABSCHNITTE:
                s = rechner.zeitraum(w.tage, von, bis)
                if s.start < w.start or (geld == "Dollar" and titel.startswith("1972")) or not w.da[s.start - 1, k.kern]:
                    continue
                out[f"{geld}, {titel}, {name}"] = dict(
                    taktik=pruefung.ohne_verlauf(pruefung.konto(gewichte(taktik, k), k, von, bis, schwelle(taktik), f.kosten)),
                    halten=pruefung.ohne_verlauf(pruefung.konto(rechner.halten_gewichte(k), k, von, bis, 0.0, f.kosten)))
    return out


def alle_krisen(f, taktik: dict, R: dict) -> list[dict]:
    """S&P 500 allein ab 1928, Nasdaq allein ab 1971, Korb aus allen Anlagen ab 1971 in Euro."""
    out = []
    for name, k in (("S&P 500 allein, Dollar", Korb(einzelmarkt(R["sp500"], "USA"))), ("Nasdaq allein, Dollar", Korb(einzelmarkt(R["nasdaq"], "USA"))),
                    ("Korb in Euro", Korb(anleger_de(R)))):
        out += [dict(x, welt=name) for x in pruefung.krisen(taktik, k, f.kosten)]
    return out


def text(f, R=None) -> str:
    e, pr, zu, si = protokoll.lade(f.name, "suche"), protokoll.lade(f.name, "pruefen"), protokoll.lade(f.name, "zufall"), siegel.lies(f.name)
    t = [f"# {f.titel}\n", f.warum + "\n"]
    if e is None:
        return "\n".join(t + ["Noch nicht gerechnet: python -m sim.suche suche " + f.name])
    t.append(f"Gerechnete Varianten: {protokoll.zaehle(f.name)}. Zukunftsblick-Test: {e['zukunftsblick']}.")
    if pr is None:
        return "\n".join(t + ["Noch nicht geprüft: python -m sim.suche pruefen " + f.name])
    taktik = aus_json(pr["gewaehlt"])
    t.append(f"{'Kandidat' if pr['bestanden'] else 'Beste Variante (Gates NICHT bestanden)'}: **{kurz(taktik)}**")
    t.append(f"Glatter Wert Lernen {z(pr['glatt_lernen'])}, Lernen und Prüfen {z(pr['glatt_gesamt'])}. "
             f"{pr['zahl_bestanden']} von {len(pr['liste'])} bestehen alle Gates.")
    for n, x in (zu or {}).items():
        t.append(f"Zufallsvergleich ({n}): p = {z(100 * x['p'], 1)} % aus {x['n']} Suchen, Zufall Mitte {z(x['mitte'])}, 95-%-Marke {z(x['p95'])}.")
    R = R or daten.reihen()
    v = pruefung.vollbild(f, taktik, R, *pruefung.PRUEFEN)
    t += _tafel("Prüfen 2013–2020, echte ETFs in Euro", v)
    if v["weitere"]:
        t += _paare("Andere Märkte und ETFs, 2013–2020 (Halten = benutzte Anlagen zu gleichen Teilen)", v["weitere"])
    t += _paare("Prüfwelten aus Indexdaten, 2013–2020", v["maerkte"])
    t += _paare("Prüfwelten aus Indexdaten, ab Beginn der Daten bis 2012", pruefung.maerkte_seit_beginn(f, taktik, R, "2012-12-31"))
    t += _paare("Lange Rechnung nach Zeitabschnitten", langzeit(f, taktik, R))
    t += ["\n**Große Einbrüche** (Ergebnis / größter Rücksetzer im Zeitraum)\n", "| Krise | Welt | Taktik | Halten |", "|---|---|---|---|"]
    for x in alle_krisen(f, taktik, R):
        t.append(f"| {x['krise']} | {x['welt']} | {z(x['taktik'], 1)} % / {z(x['taktik_dd'], 1)} % | {z(x['halten'], 1)} % / {z(x['halten_dd'], 1)} % |")
    if si is None:
        return "\n".join(t + ["\nSiegel: zu."])
    t.append(f"\nSiegel: festgeschrieben {si['festgeschrieben']}, geöffnet {si['geoeffnet'] or 'nein'}.")
    if si["ergebnis"]:
        v = si["ergebnis"]
        t += _tafel("Versiegelte Zeit ab 2021, echte ETFs in Euro", v)
        if v["weitere"]:
            t += _paare("Andere Märkte und ETFs, ab 2021", v["weitere"])
        t += _paare("Prüfwelten aus Indexdaten, ab 2021", v["maerkte"])
        t += [f"\n{x['krise']}: Taktik {z(x['taktik'], 1)} % (Rücksetzer {z(x['taktik_dd'], 1)} %), Halten {z(x['halten'], 1)} % ({z(x['halten_dd'], 1)} %)."
              for x in v["krisen"] if x["krise"] == "2022"]
    return "\n".join(t)
