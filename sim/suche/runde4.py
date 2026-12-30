"""Auswertung der Branchen-Familien (Suche 4, gemeinsam/wissen/taktik-suche-4.md).

  python -m sim.suche bericht branchen_rotation [--platz 1]

Jede Tabelle zeigt dieselben Vergleichszeilen: Kandidat A auf dem Nasdaq (soweit es ihn gibt), A auf dem US-Gesamtmarkt, den Gesamtmarkt halten und
alle Branchen zu gleichen Teilen halten. „Besser als A“ steht seit der Anmeldung fest: höherer Calmar als A auf dem Nasdaq 2013–2020 mit echten
ETFs UND 1972–2020 im Nachbau. Alles hier ist Beschreibung. Auswahl, Gates und Zufallsproben laufen über die Befehle suche, pruefen, zufall.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from sim.suche import branchen, daten, protokoll, pruefung, rechner, siegel, vergleich
from sim.suche.bausteine import aus_json, gewichte, kurz, nutzt, schwelle
from sim.suche.bericht import GATE_NAMEN, z
from sim.suche.branchen import BRANCHEN, GESAMT, S
from sim.suche.daten import datum
from sim.suche.mutation import raster
from sim.suche.suche import SAAT
from sim.suche.vergleich import A
from sim.suche.welten import Korb, anleger_de, handel_einzeln
from sim.suche.zufall import p_wert

ECHT, EURO, LERN, GANZ = "2013–2020, echte ETFs", "1972–2020, Nachbau in Euro", "Juli 1927–2012, Lernen", "Juli 1927–2020"
KRISEN = pruefung.KRISEN[:-1]                                  # ohne 2022
JAHRZEHNTE = [("1927–1939", "1927-07-01", "1939-12-31")] + [(f"{j}–{j + 9}", f"{j}-01-01", f"{j + 9}-12-31") for j in range(1940, 2010, 10)] + [("2010–2020", "2010-01-01", "2020-12-31")]
ART = {"zufall": "4-Wochen-Stücke", "zusatzprobe": "12-Wochen-Stücke", "zufallswahl": "zufällig gewählte Branchen", "lossuche": "ganze Suche mit Los statt Stärke (nur Info)"}


@dataclass
class Zeit:
    """Ein Zeitraum: Welt der Regel, A auf dem Nasdaq (oder None), A auf dem Gesamtmarkt."""
    regel: Korb
    nasdaq: Korb | None
    markt: Korb
    von: object
    bis: str


def zeiten(f, R: dict) -> dict[str, Zeit]:
    lang, de = Korb(branchen.welt_french(R)), Korb(anleger_de(R), ohne=("sp500", "dax", "gold", "anleihen"))
    ab72 = datum(de.welt.tage[de.welt.start])                  # derselbe erste Tag wie in den Berichten zu A und D (April 1972)
    return {ECHT: Zeit(f.handel(R), handel_einzeln(R, "nasdaq"), handel_einzeln(R, "sp500"), *pruefung.PRUEFEN), EURO: Zeit(lang, de, lang, ab72, "2020-12-31"),
            LERN: Zeit(lang, None, lang, branchen.WERTUNG_AB, "2012-12-31"), GANZ: Zeit(lang, None, lang, branchen.WERTUNG_AB, "2020-12-31")}


def konto(taktik: dict, korb: Korb, von, bis, faktor: float = 1.0) -> dict:
    return pruefung.konto(gewichte(taktik, korb), korb, von, bis, schwelle(taktik), rechner.KOSTEN * faktor)


def halten(korb: Korb, ks: list[int], von, bis) -> dict:
    return pruefung.konto(pruefung.fest(korb, ks), korb, von, bis, 0.0)


def vergleichszeilen(taktik: dict, t: Zeit) -> dict[str, dict | None]:
    """Die Zeilen, die in jeder Tabelle stehen."""
    return {"Branchen-Rotation": konto(taktik, t.regel, t.von, t.bis), "A auf dem Nasdaq": t.nasdaq and konto(A, t.nasdaq, t.von, t.bis), "A auf dem US-Gesamtmarkt": konto(A, t.markt, t.von, t.bis),
            "Gesamtmarkt halten": halten(t.regel, [t.regel.kern], t.von, t.bis), "alle Branchen gleich halten": halten(t.regel, nutzt(taktik, t.regel), t.von, t.bis),
            "Nasdaq halten": t.nasdaq and halten(t.nasdaq, [t.nasdaq.kern], t.von, t.bis)}


def versiegelt(f, taktik: dict, R: dict) -> dict:
    """Dieselben Zeilen für die Zeit ab 2021, nur beim Öffnen des Siegels. Name -> Kennzahlen."""
    t = Zeit(f.handel(R), handel_einzeln(R, "nasdaq"), handel_einzeln(R, "sp500"), *pruefung.VERSIEGELT)
    return {n: pruefung.ohne_verlauf(k) for n, k in vergleichszeilen(taktik, t).items()}


def besser_als_a(taktik: dict, zz: dict[str, Zeit]) -> dict:
    """Zeitraum -> (Calmar der Regel, Calmar von A, besser?)."""
    out = {}
    for n in (ECHT, EURO):
        t = zz[n]
        x, a = pruefung._calmar(konto(taktik, t.regel, t.von, t.bis)), pruefung._calmar(konto(A, t.nasdaq, t.von, t.bis))
        out[n] = (x, a, bool(x > a))
    return out


def ohne_koennen(taktik: dict, R: dict, zu: dict) -> list[dict]:
    """Was bekämen Regeln, die gar nicht auswählen, in denselben Proben? Bewertet eine Probe die Auswahl oder nur den Filter?
    Die erste hat Filter, Gewichtung und Bremse der gewählten Regel, nimmt aber alle zugelassenen Branchen (jede ein Zehntel, ohne Handelsschwelle, sonst
    würden so kleine Plätze nie gekauft). Sie bekommt denselben Abzug für frei wählbare Zahlen. Die zweite ist das Halten selbst: Wert 0, denn die
    Formel misst den Mehrwert gegen das Halten. Je Probe: Anteil der Zufalls-Ergebnisse, die mindestens so gut sind, gerechnet wie der p-Wert."""
    k = branchen.lernkorb(R)[0]
    alle = {"branchen": {**taktik["branchen"], "anzahl": len(BRANCHEN)}, "takt": taktik["takt"], "schwelle": {"punkte": 0}}
    filter_ = {}
    for fassung, kosten in (("mit Kosten", rechner.KOSTEN), ("ohne Kosten", 0.0)):
        stand = branchen.Monatsstand([k], kosten)
        filter_[fassung] = float(stand.wert(stand.zellwerte([alle]), [taktik], nur_lernen=False)[0])
    fassungen = zu.get("zufallswahl", {}).get("fassungen", {})
    suchen = [a for a in ("zufall", "zusatzprobe", "lossuche") if a in zu]
    out = [dict(name="gewählte Regel", wert=None, p={**{a: zu[a]["p"] for a in suchen}, **{f"zufallswahl, {a}": y["p"] for a, y in fassungen.items()}})]
    for name, w in (("alle Branchen gleich, derselbe Filter", filter_), ("immer halten, alle zehn gleich", dict.fromkeys(filter_, 0.0))):
        out.append(dict(name=name, wert=w["mit Kosten"], p={**{a: p_wert(w["mit Kosten"], [x["statistik"] for x in zu[a]["laeufe"]]) for a in suchen},
                                                            **{f"zufallswahl, {a}": p_wert(w[a], y["werte"]) for a, y in fassungen.items()}}))
    return out


def alle_varianten(f, zz: dict[str, Zeit]) -> list[dict]:
    """Jede Variante der Familie 2013–2020, 1972–2020 und auf „Lernen“."""
    out = []
    for t in (t for r in f.raeume for t in raster(r)):
        k = {n: konto(t, zz[n].regel, zz[n].von, zz[n].bis) for n in (ECHT, EURO, LERN)}
        out.append(dict(taktik=t, **{n: (x["monat"], x["dd"], pruefung._calmar(x)) for n, x in k.items()}))
    return out


# ---------------------------------------------------------------------------
def bestand(taktik: dict, korb: Korb, von, bis) -> dict:
    """Was lag im Depot? Anteil der Monate je Branche, mittlerer investierter Anteil, Wechsel pro Jahr (neu dazugekommene Branchen)."""
    w = korb.welt
    i = branchen.monatstage(w)
    s = rechner.zeitraum(w.tage, von, bis)
    i = i[(i >= s.start) & (i < s.stop)]
    W = branchen.auswahl(taktik["branchen"], korb, i)[1]
    da = W > 0
    neu = (da[1:] & ~da[:-1]).sum() / (len(i) / 12)
    return dict(monate=len(i), anteil={w.rollen[k]: 100 * float(da[:, k].mean()) for k in np.argsort(-da.mean(0), kind="stable") if w.klassen[k] == "branche"},
                investiert=100 * float(W.sum(1).mean()), leer=100 * float((W.sum(1) == 0).mean()), wechsel=float(neu))


def anderer_tag(taktik: dict, t: Zeit, verschoben=(0, 5, 10, 15)) -> dict[int, dict]:
    """Hängt das Ergebnis daran, dass genau am ersten Handelstag des Monats entschieden wird?"""
    i, out = branchen.monatstage(t.regel.welt), {}
    for n in verschoben:
        j = i[i + n < t.regel.welt.T] + n
        W = np.full((t.regel.welt.T, t.regel.welt.K), np.nan)
        W[0], W[j] = 0.0, branchen.auswahl(taktik["branchen"], t.regel, j)[1]
        out[n] = pruefung.konto(W, t.regel, t.von, t.bis, schwelle(taktik))
    return out


def ohne_eine(taktik: dict, t: Zeit) -> dict[str, dict]:
    """Hängt das Ergebnis an einer einzigen Branche? Jede fehlt einmal."""
    return {n: konto(taktik, Korb(t.regel.welt, ohne=(n,)), t.von, t.bis) for n in BRANCHEN}


def auswahl_je_jahrzehnt(taktik: dict, korb: Korb, n: int = 250) -> list[dict]:
    """Was brachte die Auswahl allein? Jahresrendite der Regel gegen die Mitte von n zufälligen Auswahlen mit gleichen Tagen und gleichem Einsatz, beides ohne Kosten."""
    w = korb.welt
    i = branchen.monatstage(w)
    gut, W = branchen.auswahl(taktik["branchen"], korb, i)
    Z = np.concatenate([W[:, None], branchen.losen(gut, W, n, np.random.default_rng([SAAT, 6]))], axis=1)
    E = rechner.lauf_selten(w.on, w.idt, i, Z, schwelle(taktik), 0.0)[0]
    out = []
    for name, von, bis in [*JAHRZEHNTE, ("ganze Zeit", branchen.WERTUNG_AB, "2020-12-31")]:
        s = rechner.zeitraum(w.tage, von, bis)
        x = E[s.start - 1:s.stop]
        r = 100 * ((x[-1] / x[0]) ** (365.25 / (w.tage[s.stop - 1] - w.tage[s.start - 1])) - 1)
        out.append(dict(name=name, regel=float(r[0]), los=float(np.median(r[1:])), besser_als=100 * float((r[0] > r[1:]).mean())))
    return out


def gleichlauf(R: dict) -> list[dict]:
    """Passt die Zuordnung? Monatsrenditen in Dollar, French-Branche gegen US-ETF, seit es den ETF gibt."""
    R, out = branchen.dazu(R), []
    def monate(r):
        k = daten.kalender(r.tage)
        ende = np.flatnonzero(np.concatenate([(k.month[1:] != k.month[:-1]), [True]]))
        return dict(zip(k[ende].strftime("%Y-%m"), r.close[ende]))
    for n in BRANCHEN:
        a, b = monate(R[branchen.F + n]), monate(R[S + n])
        m = sorted(set(a) & set(b))
        x, y = (np.array([q[i] for i in m]) for q in (a, b))
        jahre = (len(m) - 1) / 12
        out.append(dict(name=n, ab=m[0], gleichlauf=float(np.corrcoef(np.diff(np.log(x)), np.diff(np.log(y)))[0, 1]),
                        french=100 * float((x[-1] / x[0]) ** (1 / jahre) - 1), etf=100 * float((y[-1] / y[0]) ** (1 / jahre) - 1)))
    return out


# ---------------------------------------------------------------------------
def _k(k: dict | None) -> str:
    return "–" if k is None else f"{z(k['monat'])} % / {z(k['dd'], 1)} % / {z(k['calmar'])}"


def _tabelle(kopf: list, zeilen: list) -> list[str]:
    return ["| " + " | ".join(kopf) + " |", "|---|" + "---|" * (len(kopf) - 1), *("| " + " | ".join(str(x) for x in y) + " |" for y in zeilen)]


def _name(taktik: dict) -> str:
    p = taktik["branchen"]
    return (f"{p['anzahl']} Plätze, Rückblick {'/'.join(map(str, p['monate']))}, Filter {p['filter']}, {'gleich groß' if p['gewichtung'] == 'gleich' else 'nach Schwankung'}, "
            f"Bremse {p['bremse']}")


def text(f, R=None, platz: int | None = None) -> str:
    e, pr, zu = (protokoll.lade(f.name, n) for n in ("suche", "pruefen", "zufall"))
    si = siegel.lies(f.name)
    t = [f"# {f.titel}\n", f.warum + "\n"]
    if e is None or pr is None:
        return "\n".join(t + [f"Erst rechnen: python -m sim.suche suche {f.name}, dann pruefen"])
    R = branchen.dazu(R or daten.reihen())
    x = pr["liste"][platz - 1] if platz else pr
    taktik, tor = aus_json(x["taktik" if platz else "gewaehlt"]), x if platz else pr["gates"]
    zz = zeiten(f, R)
    t += [f"Gerechnete Varianten: {protokoll.zaehle(f.name)}. Zukunftsblick-Test: {e['zukunftsblick']}. {pr['zahl_bestanden']} von {len(pr['liste'])} bestehen alle Gates.",
          f"{f'Platz {platz} auf „Lernen“' if platz else 'Kandidat' if pr['bestanden'] else 'Beste Variante (Gates NICHT bestanden)'}: **{_name(taktik)}** ({kurz(taktik)})",
          f"Glatter Wert Lernen {z(x['glatt_lernen'])}, Lernen und Prüfen {z(x['glatt_gesamt'])}. Bester Wert auf „Lernen“ {z(e['wert_lernen']['bester'])}, Mitte aller Varianten "
          f"{z(e['wert_lernen']['median'])}, über 0: {e['wert_lernen']['positiv']}."]
    for n, y in (zu or {}).items():
        if n == "zufallswahl":
            t += [f"- {ART[n]}, {a}: p = {z(100 * v['p'], 2)} % aus {y['n']} Ziehungen (echt {z(v['echt'])}, Zufall Mitte {z(v['mitte'])}, 95-%-Marke {z(v['p95'])}, höchster {z(v['hoechster'])})"
                  for a, v in y["fassungen"].items()]
        else:
            t.append(f"- {ART[n]}: p = {z(100 * y['p'], 2)} % aus {y['n']} Suchen (echt {z(y['echt'])}, Zufall Mitte {z(y['mitte'])}, 95-%-Marke {z(y['p95'])}, höchster {z(y['hoechster'])})")
    if zu:
        y = ohne_koennen(taktik, R, zu)
        spalten = list(y[0]["p"])
        t += ["\n**Was bekäme eine Regel ohne Können in denselben Proben?** (Anteil der Zufalls-Ergebnisse, die mindestens so gut sind)\n",
              *_tabelle(["", "Wert", *(ART.get(a, a.replace("zufallswahl", "zufällige Branchen")) for a in spalten)], [[q["name"], z(x["glatt_gesamt"] if q["wert"] is None else q["wert"]), *(f"{z(100 * q['p'][a], 1)} %" for a in spalten)] for q in y]), ""]
    t.append("Gates 2013–2020: " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in tor["gates"].items()) + ".")
    # Vergleich
    v = {n: vergleichszeilen(taktik, q) for n, q in zz.items()}
    t += ["\n**Vergleich** (Ø Monat / größter Rücksetzer / Calmar)\n", *_tabelle(["", *zz], [[n, *(_k(v[q][n]) for q in zz)] for n in v[ECHT]]
          + [["Branchen-Rotation, doppelte Kosten", *(_k(konto(taktik, q.regel, q.von, q.bis, 2)) for q in zz.values())],
             ["A auf dem Nasdaq, doppelte Kosten", *(_k(q.nasdaq and konto(A, q.nasdaq, q.von, q.bis, 2)) for q in zz.values())]])]
    ba = besser_als_a(taktik, zz)
    t.append(f"\n**Besser als A nach der Vorab-Regel: {'JA' if all(y[2] for y in ba.values()) else 'NEIN'}** (" + "; ".join(f"{n}: {z(y[0], 3)} gegen {z(y[1], 3)}, {'ja' if y[2] else 'nein'}" for n, y in ba.items()) + ")")
    # Abstuerze und Jahrzehnte
    lang, eu = v[GANZ], v[EURO]
    reihen = {"Branchen-Rotation": lang["Branchen-Rotation"], "A auf dem Nasdaq": eu["A auf dem Nasdaq"], **{n: lang[n] for n in ("A auf dem US-Gesamtmarkt", "Gesamtmarkt halten", "alle Branchen gleich halten")}}
    def stueck(k, von, bis):
        return "–" if daten.tag(von) <= k["_tage"][0] and von != branchen.WERTUNG_AB else vergleich.im_abschnitt(k, von, bis)
    t += ["\n**Große Abstürze** (Nachbau, Ergebnis / größter Rücksetzer im Zeitraum)\n",
          *_tabelle(["", *reihen], [[n, *("–" if (y := stueck(k, von, bis)) == "–" else f"{z(y[0], 1)} / {z(y[1], 1)} %" for k in reihen.values())] for n, von, bis in KRISEN])]
    zeilen = []
    for n, von, bis in JAHRZEHNTE:
        q = {"Branchen-Rotation": konto(taktik, zz[GANZ].regel, von, bis), "A auf dem Nasdaq": konto(A, zz[EURO].nasdaq, von, bis) if von >= "1980" else None,
             "A auf dem US-Gesamtmarkt": konto(A, zz[GANZ].markt, von, bis), "Gesamtmarkt halten": halten(zz[GANZ].regel, [zz[GANZ].regel.kern], von, bis),
             "alle Branchen gleich halten": halten(zz[GANZ].regel, nutzt(taktik, zz[GANZ].regel), von, bis)}
        zeilen.append([n, *("–" if k is None else f"{z(k['monat'])} / {z(k['dd'], 1)} %" for k in q.values())])
    t += ["\n**Jahrzehnte** (Nachbau, Ø Monat / größter Rücksetzer)\n", *_tabelle(["", *reihen], zeilen)]
    y = auswahl_je_jahrzehnt(taktik, zz[GANZ].regel)
    t += ["\n**Was bringt die Auswahl allein?** Jahresrendite ohne Kosten: die stärksten Branchen gegen zufällig gewählte, gleiche Tage, gleicher Einsatz (250 Ziehungen)\n",
          *_tabelle(["", "stärkste", "zufällige, Mitte", "Unterschied", "besser als so viel % der Ziehungen"],
                    [[q["name"], f"{z(q['regel'], 1)} %", f"{z(q['los'], 1)} %", f"{z(q['regel'] - q['los'], 1)}", f"{z(q['besser_als'], 0)} %"] for q in y])]
    # Depot
    t.append("")
    for n in (ECHT, GANZ):
        y = bestand(taktik, zz[n].regel, zz[n].von, zz[n].bis)
        t.append(f"Depot {n}: im Mittel {z(y['investiert'], 0)} % investiert, in {z(y['leer'], 0)} % der Monate alles bar, {z(y['wechsel'], 1)} neue Branchen pro Jahr. Im Depot in % der Monate: "
                 + ", ".join(f"{b} {z(a, 0)}" for b, a in y["anteil"].items()) + ".")
    # Pflichtangaben
    q = zz[ECHT]
    m, a = vergleich.startmonate(q.regel, taktik, "2011-01", "2018-01", q.bis), vergleich.startmonate(q.nasdaq, A, "2011-01", "2018-01", q.bis)
    t.append(f"\nStartmonate 2011-01 bis 2018-01, Ende 2020: Calmar besser als Gesamtmarkt halten in {m['gegen_halten']} von {m['zahl']}, auch besser als alle Branchen gleich in {m['gate']} "
             f"(doppelte Kosten {m['gate_doppelte_kosten']}), besser als A in {sum(m['je_start'][i][0] > a['je_start'][i][0] for i in m['je_start'])}.")
    nb, c, c_a = tor["nachbarn"], max(pruefung._calmar(y) for y in (v[ECHT]["Gesamtmarkt halten"], v[ECHT]["alle Branchen gleich halten"])), v[ECHT]["A auf dem Nasdaq"]["calmar"]
    t.append(f"Nachbarn 2013–2020: {sum(n['calmar'] > c for n in nb)} von {len(nb)} besser als Halten ({z(c)}), {sum(n['calmar'] > c_a for n in nb)} besser als A ({z(c_a)}): " + ", ".join(z(n["calmar"]) for n in nb) + ".")
    for n, (x_, k) in {"Branchen-Rotation": (taktik, q.regel), "A auf dem Nasdaq": (A, q.nasdaq)}.items():
        y = vergleich.handelszeit(gewichte(x_, k), k, q.von, q.bis, schwelle(x_))
        o = vergleich.auftraege(gewichte(x_, k), k, q.von, q.bis, schwelle(x_))
        t.append(f"Handelszeit 2013–2020, {n}: Eröffnung {_k(y['eroeffnung'])}, Schluss desselben Tages {_k(y['schluss'])}, einen Tag später {_k(y['tag_spaeter'])}. "
                 f"Aufträge pro Jahr: {z(o['je_jahr'], 0)} an {z(o['tage_je_jahr'], 0)} Tagen, {o['verkaeufe']} Verkäufe.")
    for n in (ECHT, EURO):
        y = pruefung.vorsprung({"taktik": pruefung.monatsstaende(v[n]["Branchen-Rotation"]), "a": pruefung.monatsstaende(v[n]["A auf dem Nasdaq"])}, "a")
        t.append(f"Wie sicher ist der Abstand zu A ({n}, Monate neu gewürfelt)? Mehr Rendite in {z(100 * y['rendite'], 0)} %, kleinerer Rücksetzer in {z(100 * y['dd'], 0)} %, besserer Calmar in "
                 f"{z(100 * y['calmar'], 0)} % der Fälle.")
    for n in (ECHT, GANZ):
        t.append(f"Entscheidung am 1., 6., 11., 16. Handelstag des Monats ({n}): " + ", ".join(_k(y) for y in anderer_tag(taktik, zz[n]).values()) + ".")
        t.append(f"Ohne eine Branche ({n}): " + ", ".join(f"{b} {_k(y)}" for b, y in ohne_eine(taktik, zz[n]).items()) + ".")
    us = Korb(branchen.welt_etf(R, nur_us=True))
    t.append(f"Nur US-ETFs mal Dollarkurs, ohne Umschalten auf Xetra, 2013–2020: {_k(konto(taktik, us, q.von, q.bis))}. Dieselbe Regel 2013–2020 auf den French-Daten: "
             f"{_k(konto(taktik, zz[GANZ].regel, q.von, q.bis))}. Mit den US-ETFs 2000–2012: {_k(konto(taktik, us, '2000-01-01', '2012-12-31'))}, French-Daten 2000–2012: "
             f"{_k(konto(taktik, zz[GANZ].regel, '2000-01-01', '2012-12-31'))}.")
    t += ["\n**Passt die Zuordnung?** Monatsrenditen in Dollar, French-Branche gegen US-ETF bis 2020\n",
          *_tabelle(["Branche", "ab", "Gleichlauf", "French pro Jahr", "ETF pro Jahr"], [[y["name"], y["ab"], z(y["gleichlauf"]), f"{z(y['french'], 1)} %", f"{z(y['etf'], 1)} %"] for y in gleichlauf(R)])]
    # die 20 besten und alle Varianten
    t += [f"\n**Die {len(pr['liste'])} besten auf „Lernen“ in den Gates 2013–2020**\n",
          *_tabelle(["Variante", "Wert Lernen", "Wert bis 2020", "2013–2020", "verfehlt"],
                    [[_name(y["taktik"]), z(y["glatt_lernen"]), z(y["glatt_gesamt"]), _k(y["ergebnis"]), ", ".join(k for k, ok in y["gates"].items() if not ok) or "nichts"] for y in pr["liste"]])]
    y = protokoll.lade("alle", "eichung4")
    if y and y["faelle"] and f.name == "branchen_rotation":
        from sim.suche import eichung4
        t += ["\n**Könnte eine gute Rotation bestehen?** Erfundene Rotationen mit Vorwissen über den nächsten Monat, Zahl der bestandenen Fälle\n", eichung4.tabelle(y["faelle"])]
    if platz:
        return "\n".join(t)
    l = alle_varianten(f, zz)
    a13, a72 = (ba[n][1] for n in (ECHT, EURO))
    t += [f"\n**Alle {len(l)} Varianten** (Ø Monat / größter Rücksetzer / Calmar)\n", *_tabelle(["Variante", ECHT, EURO, LERN], [[_name(y["taktik"]), *(f"{z(y[n][0])} % / {z(y[n][1], 1)} % / {z(y[n][2])}" for n in (ECHT, EURO, LERN))] for y in l]),
          f"\nCalmar besser als A: {sum(y[ECHT][2] > a13 for y in l)} in {ECHT}, {sum(y[EURO][2] > a72 for y in l)} in {EURO}, {sum(y[ECHT][2] > a13 and y[EURO][2] > a72 for y in l)} in beiden. "
          f"Rücksetzer höchstens 20 %: {sum(y[ECHT][1] >= -20 for y in l)} in {ECHT}, {sum(y[EURO][1] >= -20 for y in l)} in {EURO}, {sum(y[LERN][1] >= -20 for y in l)} in {LERN}.",
          f"\nSiegel: {'zu' if si is None else 'festgeschrieben ' + si['festgeschrieben'] + ', geöffnet ' + (si['geoeffnet'] or 'nein')}."]
    if si and si["ergebnis"]:
        g = si["ergebnis"]["gates"]
        t += [f"Gates ab 2021 (bis {si['ergebnis']['bis']}): " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in g["gates"].items()) + ".\n",
              *_tabelle(["", "ab 2021"], [[n, _k(k)] for n, k in si["ergebnis"]["vergleich"].items()])]
    return "\n".join(t)
