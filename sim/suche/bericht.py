"""Bericht zu einer Familie als Markdown-Text, aus den gespeicherten Ergebnissen und (bis 2020) frisch gerechnet."""
from __future__ import annotations

import csv

import numpy as np

from sim.suche import daten, protokoll, pruefung, rechner, siegel
from sim.suche.bausteine import aus_json, gewichte, kurz, schwelle
from sim.suche.welten import Korb, Welt, anleger_de, anleger_us, einzelmarkt, koerbe, maerkte, mehrmarkt

GATE_NAMEN = {"calmar": "Calmar besser als Halten", "dd": "Rücksetzer höchstens 20 %", "jahre": "60 % der Jahre im Plus",
              "nachbarn": "Nachbarn mindestens 70 %", "kosten2": "auch bei doppelten Kosten besser", "trades": "genug Trades"}
DREI = (("Taktik", "taktik"), ("H1", "h1"), ("Halten", "halten"))
NL = chr(10)


def z(x, n=2) -> str:
    """Zahl mit deutschem Komma."""
    return "–" if x is None else f"{x:.{n}f}".replace("-", "−").replace(".", ",")


# ---------------------------------------------------------------------------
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
    t.append(f"Im Mittel investiert: {z(100 * x['investiert'], 0)} %. Tage mehr als 10 % unter dem Hoch: {tor['ergebnis']['tage_ueber_10_unter']} von "
             f"{tor['ergebnis']['tage']} (H1: {v['h1']['tage_ueber_10_unter']}). Depot am letzten Tag: "
             + (", ".join(f"{r} {z(100 * w, 0)} %" for r, w in x["heute"].items() if w) or "alles bar") + ".")
    t.append("Je Jahr: " + ", ".join(f"{j} {z(r, 1)} %" for j, r in tor["ergebnis"]["je_jahr"].items()) + ".")
    s = {n: pruefung.vorsprung(v["verlauf"], a) for n, a in DREI[1:]}
    t.append("Wie sicher ist der Vorsprung? Monate neu gewürfelt: " + "; ".join(
        f"gegen {n} mehr Rendite in {z(100 * x['rendite'], 0)} %, kleinerer Rücksetzer in {z(100 * x['dd'], 0)} %, besserer Calmar in {z(100 * x['calmar'], 0)} % der Fälle "
        f"(Calmar an Monatsenden {z(x['calmar_monatsenden'])} gegen {z(x['calmar_monatsenden_gegen'])})" for n, x in s.items()) + ".")
    return t


def _paare(titel: str, d: dict) -> list[str]:
    t = [f"\n**{titel}** (Rendite pro Jahr / größter Rücksetzer / Calmar)\n", "| Markt | Taktik | H1 | Halten |", "|---|---|---|---|"]
    for n, p in d.items():
        t.append(f"| {n} | " + " | ".join(f"{z(p[a]['jahr'], 1)} % / {z(p[a]['dd'], 1)} % / {z(p[a]['calmar'])}" for _, a in DREI) + " |")
    return t


# ---------------------------------------------------------------------------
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
                if s.start < w.start or (geld == "Dollar" and titel.startswith("1972")) or (not f.mischung and not w.da[s.start - 1, k.kern]):
                    continue
                out[f"{geld}, {titel}, {name}"] = pruefung.paar(f, taktik, k, von, bis, rechner.halten_gewichte(k))
    return out


def alle_krisen(f, taktik: dict, R: dict) -> list[dict]:
    """S&P 500 allein ab 1928, Nasdaq allein ab 1971, Korb aus allen Anlagen ab 1971 in Euro."""
    out = []
    for name, k in (("S&P 500 allein, Dollar", Korb(einzelmarkt(R["sp500"], "USA"))), ("Nasdaq allein, Dollar", Korb(einzelmarkt(R["nasdaq"], "USA"))),
                    ("Korb in Euro", Korb(anleger_de(R)))):
        out += [dict(x, welt=name) for x in pruefung.krisen(taktik, k, f.kosten)]
    return out


def ganze_geschichte(f, taktik: dict, R: dict) -> list[str]:
    """Deutscher Anleger 1972 bis 2020 aus Indexdaten: Kennzahlen, halber Einsatz und Kill-Switch über fast 50 Jahre."""
    k = Korb(anleger_de(R), ohne=() if f.mischung else EIN_MARKT[0][1])
    von, bis, h, W = daten.datum(k.welt.tage[k.welt.start]), "2020-12-31", schwelle(taktik), gewichte(taktik, k)
    voll, halb = pruefung.konto(W, k, von, bis, h, f.kosten), pruefung.konto(W, k, von, bis, h, f.kosten, 0.5)
    voll_nb, halb_nb = (pruefung.konto(W, k, von, bis, h, f.kosten, e, pruefung.NOTBREMSE) for e in (1.0, 0.5))
    h1 = pruefung.konto(pruefung.h1_gewichte(k), k, von, bis, pruefung.H1_SCHWELLE, f.kosten)
    halten = pruefung.konto(rechner.halten_gewichte(k), k, von, bis, 0.0, f.kosten)
    return [f"{NL}**Ganze Geschichte in Euro, {von.year} bis 2020, {'alle Anlagen' if f.mischung else 'nur Nasdaq'} (Nachbau aus Indexdaten)**{NL}", KOPF,
            zeile("Taktik", voll), zeile("H1", h1), zeile("Halten (alle Anlagen gleich)" if f.mischung else "Halten", halten),
            zeile("Taktik, Einsatz 50 %", halb), zeile(f"Taktik mit Kill-Switch 10 % ({len(voll_nb['notbremse'])}x ausgelöst)", voll_nb),
            zeile(f"Einsatz 50 % mit Kill-Switch ({len(halb_nb['notbremse'])}x)", halb_nb)]


def ausfuehrung(f, taktik: dict, R: dict) -> list[str]:
    """Wie empfindlich ist das Ergebnis, wenn später oder zum Schluss gehandelt wird? Nur 2013–2020, echte ETFs."""
    k = f.handel(R)
    w, W, h = k.welt, gewichte(taktik, k), schwelle(taktik)
    zum_schluss = Welt(w.name, w.gruppe, w.tage, w.rollen, w.klassen, w.on * w.idt, np.ones_like(w.idt), w.wert, w.sig, w.start)
    t = [f"{NL}**Ausführung, 2013–2020**{NL}", "| Handel | Ø Monat | Rücksetzer | Calmar |", "|---|---|---|---|"]
    for name, korb, X in (("nächste Eröffnung (Regel)", k, W), ("nächster Schluss", Korb(zum_schluss, ohne=k.ohne), W),
                          ("Eröffnung einen Tag später", k, np.concatenate([W[:1], W[:-1]])), ("Eröffnung zwei Tage später", k, np.concatenate([W[:2], W[:-2]]))):
        x = pruefung.konto(X, korb, *pruefung.PRUEFEN, h, f.kosten)
        t.append(f"| {name} | {z(x['monat'])} % | {z(x['dd'], 1)} % | {z(x['calmar'])} |")
    return t


def zweifach(R: dict, gebuehr: float = 0.6) -> daten.Reihe:
    """Nachbau eines 2x-ETF auf den Nasdaq in Dollar: jeden Tag doppelte Bewegung, minus Geldmarktzins und Gebühr pro Jahr."""
    n, geld = R["nasdaq"], R["geldmarkt_us"]
    eroeffnung = n.tr * n.handel / n.close
    zins = daten._asof(n.tage, geld.tage, geld.close)
    kosten = zins[1:] / zins[:-1] - 1 + gebuehr / 100 * np.diff(n.tage) / 365
    c = 100 * np.cumprod(np.concatenate([[1.0], 1 + 2 * (n.tr[1:] / n.tr[:-1] - 1) - kosten]))
    o = np.concatenate([[100.0], c[:-1] * (1 + 2 * (eroeffnung[1:] / n.tr[:-1] - 1))])
    return daten.Reihe("nasdaq2x", n.tage, o, c, np.ones(len(c)))


def hebel_anhang(f, taktik: dict, R: dict) -> list[str]:
    """Nur Vorschlag, kein Kandidat: dieselben Signale mit einem 2x-Nasdaq-ETF, rückwärts bis 1972 nachgebaut."""
    k = Korb(mehrmarkt("2x", "Hebel", [("nasdaq", "aktie", zweifach(R), None, R["nasdaq"])], "1971-02-05"))
    d = {n: pruefung.paar(f, taktik, k, von, bis, rechner.halten_gewichte(k)) for n, von, bis in
         (("1972–1999", "1972-06-01", "1999-12-31"), ("2000–2012", "2000-01-01", "2012-12-31"), ("2013–2020", "2013-01-01", "2020-12-31"))}
    return _paare("Anhang Hebel: 2x-Nasdaq in Dollar, Nachbau", d)


# ---------------------------------------------------------------------------
def text(f, R=None, platz: int | None = None) -> str:
    """Alles zur gewählten Variante. platz = stattdessen die Variante auf diesem Platz der 20 besten (glatter Wert auf „Lernen“)."""
    e, pr, zu, si = protokoll.lade(f.name, "suche"), protokoll.lade(f.name, "pruefen"), protokoll.lade(f.name, "zufall"), siegel.lies(f.name)
    t = [f"# {f.titel}\n", f.warum + "\n"]
    if e is None:
        return "\n".join(t + ["Noch nicht gerechnet: python -m sim.suche suche " + f.name])
    t.append(f"Gerechnete Varianten: {protokoll.zaehle(f.name)}. Zukunftsblick-Test: {e['zukunftsblick']}.")
    if pr is None:
        return "\n".join(t + ["Noch nicht geprüft: python -m sim.suche pruefen " + f.name])
    x = pr["liste"][platz - 1] if platz else pr
    taktik = aus_json(x["taktik" if platz else "gewaehlt"])
    name = f"Platz {platz} auf „Lernen“" if platz else "Kandidat" if pr["bestanden"] else "Beste Variante (Gates NICHT bestanden)"
    t.append(f"{name}: **{kurz(taktik)}**")
    t.append(f"Glatter Wert Lernen {z(x['glatt_lernen'])}, Lernen und Prüfen {z(x['glatt_gesamt'])}. "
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
    t += ausfuehrung(f, taktik, R)
    t += ganze_geschichte(f, taktik, R)
    t += _paare("Lange Rechnung nach Zeitabschnitten", langzeit(f, taktik, R))
    if not f.mischung:
        t += hebel_anhang(f, taktik, R)
    t += ["\n**Große Einbrüche** (Ergebnis / größter Rücksetzer im Zeitraum)\n", "| Krise | Welt | Taktik | H1 | Halten |", "|---|---|---|---|---|"]
    for x in alle_krisen(f, taktik, R):
        t.append(f"| {x['krise']} | {x['welt']} | " + " | ".join(f"{z(x[a], 1)} % / {z(x[a + '_dd'], 1)} %" for _, a in DREI) + " |")
    if platz:
        return "\n".join(t)
    if si is None:
        return "\n".join(t + ["\nSiegel: zu."])
    t.append(f"\nSiegel: festgeschrieben {si['festgeschrieben']}, geöffnet {si['geoeffnet'] or 'nein'}.")
    if si["ergebnis"]:
        v = si["ergebnis"]
        t += _tafel("Versiegelte Zeit ab 2021, echte ETFs in Euro", v)
        if v["weitere"]:
            t += _paare("Andere Märkte und ETFs, ab 2021", v["weitere"])
        t += _paare("Prüfwelten aus Indexdaten, ab 2021", v["maerkte"])
        for x in v["krisen"]:
            if x["krise"] == "2022":
                t.append("\n2022: " + ", ".join(f"{n} {z(x[a], 1)} % (Rücksetzer {z(x[a + '_dd'], 1)} %)" for n, a in DREI) + ".")
    return "\n".join(t)


# ---------------------------------------------------------------------------
def alle_varianten(namen: list[str]) -> list[dict]:
    """Jede je gerechnete Variante der Familien, aus der Rohliste, ohne Doppelte."""
    da = {}
    for n in namen:
        p = protokoll.ordner(n) / "varianten.csv"
        if p.exists():
            with p.open(encoding="utf-8", newline="") as f:
                da.update({x["taktik"]: None for x in csv.DictReader(f, delimiter=";")})
    return [aus_json(t) for t in da]


def grenze(R: dict, taktiken: list[dict], ziel: float = 1.0, dd_max: float = 20.0, kosten: float = rechner.KOSTEN, stueck: int = 60) -> list[dict]:
    """Obergrenze im Rückblick: Was hätte die beste aller gerechneten Varianten je Prüfwelt über die GANZE Zeit bis 2020
    gebracht, wenn man sie vorher gekannt hätte? Keine Auswahl, sondern die Antwort auf „gibt es das überhaupt?“."""
    erg = {}
    for st in rechner.stapeln(maerkte(R) + koerbe(R)):
        for i in range(0, len(taktiken), stueck):
            teil = taktiken[i:i + stueck]
            W = st.tafel(len(teil))
            for a, k in enumerate(st.koerbe):
                for v, t in enumerate(teil):
                    st.eintragen(W, a, v, gewichte(t, k))
            E, _, _ = rechner.lauf(st.on, st.idt, W, np.array([schwelle(t) for t in teil]), kosten)
            for a, k in enumerate(st.koerbe):
                e = E[st.ab[a] + k.welt.start - 1:, a]
                jahre = (k.welt.tage[-1] - k.welt.tage[k.welt.start - 1]) / 365.25
                erg.setdefault(id(k), (k, []))[1].append(np.stack([100 * ((e[-1] / e[0]) ** (1 / (12 * jahre)) - 1),
                                                                  100 * (1 - (e / np.maximum.accumulate(e, axis=0)).min(0))]))
    out = []
    for k, x in erg.values():
        monat, dd = np.concatenate(x, axis=1)
        ab = daten.datum(k.welt.tage[k.welt.start])
        h = pruefung.konto(rechner.halten_gewichte(k), k, ab, "2020-12-31", 0.0, kosten)
        ruhig, stark = dd <= dd_max, monat >= ziel
        i = int(np.argmax(np.where(ruhig, monat, -np.inf))) if ruhig.any() else None
        j = int(np.argmin(np.where(stark, dd, np.inf))) if stark.any() else None
        out.append(dict(welt=k.name, ab=ab.year, varianten=len(monat), beides=int((ruhig & stark).sum()), ruhig=int(ruhig.sum()), stark=int(stark.sum()),
                        beste_ruhige=None if i is None else dict(monat=float(monat[i]), dd=float(-dd[i]), taktik=kurz(taktiken[i])),
                        ruhigste_starke=None if j is None else dict(monat=float(monat[j]), dd=float(-dd[j]), taktik=kurz(taktiken[j])),
                        halten=dict(monat=h["monat"], dd=h["dd"])))
    return out


def grenze_text(liste: list[dict]) -> str:
    t = ["| Prüfwelt | ab | Halten | Varianten mit ≥ 1 % pro Monat UND Rücksetzer ≤ 20 % | bester Ø Monat bei Rücksetzer ≤ 20 % | kleinster Rücksetzer bei ≥ 1 % pro Monat |",
         "|---|---|---|---|---|---|"]
    for x in liste:
        a, b = x["beste_ruhige"], x["ruhigste_starke"]
        t.append(f"| {x['welt']} | {x['ab']} | {z(x['halten']['monat'])} % / {z(x['halten']['dd'], 0)} % | {x['beides']} von {x['varianten']} | "
                 f"{'–' if a is None else z(a['monat']) + ' % (' + z(a['dd'], 0) + ' %)'} | {'–' if b is None else z(b['dd'], 0) + ' % (' + z(b['monat']) + ' %)'} |")
    return "\n".join(t)
