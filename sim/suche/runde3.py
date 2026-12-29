"""Auswertung der Familien mit Frühwarner (Suche 3, gemeinsam/wissen/taktik-suche-3.md): die gewählte Regel gegen Kandidat A.

  python -m sim.suche bericht marktbreite | kreditklima | angstkurve [--platz 1]

„Besser als A“ steht seit der Anmeldung fest: höherer Calmar als A in 2013–2020 (SXRV.DE) UND in der längsten Zeit, die der Warner
hergibt (Nasdaq in Euro aus Indexdaten). A wird dafür über genau dieselben Tage gerechnet. Bei der Marktbreite dazu die Gegenprobe nur
mit den Jahren, in denen genug Aktien Kurse haben (ab 2003 mehr als 50 %, ab 2008 mehr als 60 % der Mitglieder).
Alles hier ist Beschreibung. Auswahl, Gates und Zufallsproben laufen über dieselben Befehle wie bei den Familien A bis E.
"""
from __future__ import annotations

import numpy as np

from sim.suche import daten, protokoll, pruefung, rechner, siegel, vergleich, warner
from sim.suche.bausteine import _warnung, aus_json, gewichte, kurz, schwelle
from sim.suche.bericht import GATE_NAMEN, z
from sim.suche.daten import datum, tag
from sim.suche.mutation import raster
from sim.suche.suche import SAAT
from sim.suche.vergleich import A

ECHT = "2013–2020, SXRV.DE"
KRISEN = [("März 2000–März 2003", "2000-03-01", "2003-03-31"), ("Okt. 2007–März 2009", "2007-10-01", "2009-03-31"), ("Feb.–April 2020", "2020-02-01", "2020-04-30")]
ART = {"zufall": "4-Wochen-Stücke", "zusatzprobe": "12-Wochen-Stücke", "verschiebung": "Warner verschoben", "vertauschung": "Warner in Stücken vertauscht (nur Info)"}


def zeiten(gruppe: str, R: dict) -> dict:
    """Name -> (Korb, von, bis). An zweiter Stelle steht immer die längste Zeit."""
    n, ab = warner.nachbau(gruppe, R), warner.GRUPPEN[gruppe].ab
    out = {ECHT: (warner.handel(gruppe, R), *pruefung.PRUEFEN), f"{ab[:4]}–2020, Nachbau": (n, ab, "2020-12-31")}
    if gruppe == "marktbreite":
        out |= {"2003–2020, Nachbau": (n, "2003-01-01", "2020-12-31"), "2008–2020, Nachbau": (n, "2008-01-01", "2020-12-31")}
    return out


def konto(taktik: dict, korb, von, bis, faktor: float = 1.0) -> dict:
    return pruefung.konto(gewichte(taktik, korb), korb, von, bis, schwelle(taktik), rechner.KOSTEN * faktor)


def halten(korb, von, bis) -> dict:
    return pruefung.konto(pruefung.fest(korb, [korb.kern]), korb, von, bis, 0.0)


def besser_als_a(gruppe: str, taktik: dict, R: dict) -> dict:
    """Zeitraum -> (Calmar der Regel, Calmar von A, besser?)."""
    out = {}
    for name, (k, von, bis) in zeiten(gruppe, R).items():
        t, a = (pruefung._calmar(konto(x, k, von, bis)) for x in (taktik, A))
        out[name] = (t, a, bool(t > a))
    return out


def alle_varianten(f, R: dict) -> list[dict]:
    """Jede Variante der Familie in beiden Zeiträumen neben A."""
    out, zz = [], dict(list(zeiten(f.name, R).items())[:2])
    a = [pruefung._calmar(konto(A, *x)) for x in zz.values()]
    for t in (t for r in f.raeume for t in raster(r)):
        k = [konto(t, *x) for x in zz.values()]
        c = [pruefung._calmar(x) for x in k]
        out.append(dict(taktik=t, monat=[x["monat"] for x in k], dd=[x["dd"] for x in k], calmar=c, besser=[bool(x > y) for x, y in zip(c, a)]))
    return out


def _warner_teil(taktik: dict) -> tuple[str, dict]:
    b = "warner" if "warner" in taktik else "warner_bremse"
    return b, taktik[b]


def verschobene_regel(gruppe: str, taktik: dict, R: dict, n: int = 1000) -> dict:
    """Die gewählte Regel in der längsten Zeit, aber mit n Verschiebungen ihres Warners: Wie oft wird der Calmar mindestens so gut wie in
    echt, und wie oft schlägt sie trotz falscher Zeit A? Hier ist nichts ausgesucht, deshalb ist das die schärfste Frage an den Warner."""
    p = _warner_teil(taktik)[1]
    k, von, bis = list(zeiten(gruppe, R).values())[1]
    w, s, name = k.welt, rechner.zeitraum(k.welt.tage, von, bis), p["art"] + str(p.get("laenge", ""))
    werte, karte = w.warner[name]
    ab = int(np.argmax(np.isfinite(werte)))
    rng, m = np.random.default_rng([SAAT, 3]), len(werte) - ab
    spalten = [gewichte(taktik, k)[s, k.kern]]
    for _ in range(n):
        w.warner[name] = np.concatenate([np.full(ab, np.nan), np.roll(werte[ab:], warner.JAHR + int(rng.integers(m - 2 * warner.JAHR + 1)))]), karte
        w.cache.pop(("warner", name), None)
        spalten.append(gewichte(taktik, k)[s, k.kern])
    W = np.stack(spalten, 1)[:, None, :, None]
    E = rechner.lauf(w.on[s][:, None, [k.kern]], w.idt[s][:, None, [k.kern]], W, schwelle(taktik))[0][:, 0]
    e = np.concatenate([np.ones((1, n + 1)), E])
    jahre = (w.tage[s.stop - 1] - w.tage[s.start]) / 365.25
    c = (e[-1] ** (1 / jahre) - 1) / np.maximum((1 - e / np.maximum.accumulate(e, 0)).max(0), 1e-9)
    a = pruefung._calmar(konto(A, k, von, bis))
    return dict(echt=float(c[0]), mitte=float(np.median(c[1:])), so_gut=float((c[1:] >= c[0]).mean()), schlaegt_a=float((c[1:] > a).mean()), a=a, n=n)


def startmonate(gruppe: str, taktik: dict, R: dict) -> dict:
    """Start in jedem Monat von Januar 2011 bis Januar 2018, Ende immer Dezember 2020: gegen Halten (das Gate) und gegen A."""
    k = warner.handel(gruppe, R)
    t, a = (vergleich.startmonate(k, x, "2011-01", "2018-01", pruefung.PRUEFEN[1]) for x in (taktik, A))
    m = t["je_start"]
    return dict(zahl=t["zahl"], gate=t["gate"], gate_doppelte_kosten=t["gate_doppelte_kosten"], gate_a=a["gate"],
                gegen_a=sum(m[i][0] > a["je_start"][i][0] for i in m))


def vorwarnung(gruppe: str, taktik: dict, R: dict) -> list[dict]:
    """Was hat der Warner am Hoch des Nasdaq vor den großen Abstürzen gesagt, und wann kam die erste Warnung danach?"""
    k = warner.maerkte(gruppe, R)[1]                                           # Nasdaq in Dollar, eigener Kalender
    w, p, out = k.welt, _warner_teil(taktik)[1], []
    warnt, c = _warnung(p, k)[0], w.sig[0][0]
    for name, von, bis in KRISEN:
        a, b = (int(np.searchsorted(w.tage, tag(x))) for x in (von, bis))
        if a < w.start:
            continue
        i = a - 20 + int(np.argmax(c[a - 20:b]))
        j = i + 1 + int(np.argmax(warnt[i + 1:])) if warnt[i + 1:].any() else None
        an = warnt[i + 1]
        seit = i + 1
        while an and seit > 0 and warnt[seit - 1]:
            seit -= 1
        out.append(dict(name=name, hoch=str(datum(w.tage[i]).date()), schon=str(datum(w.tage[seit]).date()) if an else None,
                        erste=None if j is None else str(datum(w.tage[j]).date()), verlust=None if j is None else 100 * float(c[j - 1] / c[i] - 1),
                        anteil=100 * float(warnt[i + 1:b].mean())))
    return out


# ---------------------------------------------------------------------------
def _k(k: dict) -> str:
    return f"{z(k['monat'])} % / {z(k['dd'], 1)} % / {z(k['calmar'])}"


def text(f, R=None, platz: int | None = None) -> str:
    e, pr, zu = (protokoll.lade(f.name, n) for n in ("suche", "pruefen", "zufall"))
    si = siegel.lies(f.name)
    t = [f"# {f.titel}\n", f.warum + "\n"]
    if e is None or pr is None:
        return "\n".join(t + [f"Erst rechnen: python -m sim.suche suche {f.name}, dann pruefen"])
    R = R or daten.reihen()
    x = pr["liste"][platz - 1] if platz else pr
    taktik = aus_json(x["taktik" if platz else "gewaehlt"])
    tor = x if platz else pr["gates"]
    t.append(f"Gerechnete Varianten: {protokoll.zaehle(f.name)}. Zukunftsblick-Test: {e['zukunftsblick']}. {pr['zahl_bestanden']} von {len(pr['liste'])} bestehen alle Gates.")
    t.append(f"{f'Platz {platz} auf „Lernen“' if platz else 'Kandidat' if pr['bestanden'] else 'Beste Variante (Gates NICHT bestanden)'}: **{kurz(taktik)}**")
    t.append(f"Glatter Wert Lernen {z(x['glatt_lernen'])}, Lernen und Prüfen {z(x['glatt_gesamt'])}. Bester Wert auf „Lernen“ {z(e['wert_lernen']['bester'])}, Mitte aller Varianten "
             f"{z(e['wert_lernen']['median'])}, über 0: {e['wert_lernen']['positiv']}.")
    for n, y in (zu or {}).items():
        t.append(f"- {ART[n]}: p = {z(100 * y['p'], 1)} % aus {y['n']} Suchen (echt {z(y['echt'])}, Zufall Mitte {z(y['mitte'])}, 95-%-Marke {z(y['p95'])}, höchster {z(y['hoechster'])})")
    t.append("Gates 2013–2020: " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in tor["gates"].items()) + ".")
    # gegen A
    b, p = _warner_teil(taktik)
    varianten = {"gewählte Regel": taktik, "Warner allein": {"warner": {a: v for a, v in p.items() if a != "rest"}, "schwelle": taktik["schwelle"]},
                 **{f"A mit Bremse, Rest {r} %": {**{a: v for a, v in A.items() if a != "schwelle"}, "warner_bremse": {**{a: v for a, v in p.items() if a != "rest"}, "rest": r},
                                                 "schwelle": taktik["schwelle"]} for r in (0, 50)}, "Kandidat A": A}
    zz = zeiten(f.name, R)
    t += ["\n**Gegen A** (Ø Monat / größter Rücksetzer / Calmar)\n", "| | " + " | ".join(zz) + " |", "|---|" + "---|" * len(zz)]
    t += [f"| {n} | " + " | ".join(_k(konto(v, *q)) for q in zz.values()) + " |" for n, v in varianten.items()]
    t.append("| Nasdaq halten | " + " | ".join(_k(halten(*q)) for q in zz.values()) + " |")
    t.append("| gewählte Regel, doppelte Kosten | " + " | ".join(_k(konto(taktik, *q, faktor=2)) for q in zz.values()) + " |")
    t.append("| A, doppelte Kosten | " + " | ".join(_k(konto(A, *q, faktor=2)) for q in zz.values()) + " |")
    ba = besser_als_a(f.name, taktik, R)
    zwei = list(ba.values())[:2]
    t.append(f"\n**Besser als A nach der Vorab-Regel: {'JA' if all(y[2] for y in zwei) else 'NEIN'}** (" + "; ".join(f"{n}: {z(y[0], 3)} gegen {z(y[1], 3)}, {'ja' if y[2] else 'nein'}" for n, y in ba.items()) + ")")
    # Abstürze
    k, von, bis = list(zz.values())[1]
    v = {"gewählte Regel": konto(taktik, k, von, bis), "A": konto(A, k, von, bis), "Halten": halten(k, von, bis)}
    t += ["\n**Große Abstürze** (Nachbau, Ergebnis / größter Rücksetzer im Zeitraum)\n", "| | " + " | ".join(v) + " |", "|---|" + "---|" * len(v)]
    t += [f"| {n} | " + " | ".join("{} / {} %".format(*(z(y, 1) for y in vergleich.im_abschnitt(q, a, c))) for q in v.values()) + " |" for n, a, c in KRISEN]
    t += ["\n**Was sagte der Warner am Hoch?** (Nasdaq in Dollar)\n", "| Absturz | Hoch | Warnung schon am Hoch? | erste Warnung danach | Nasdaq da schon | Warnung an so viel % der Tage bis zum Ende |", "|---|---|---|---|---|---|"]
    t += [f"| {y['name']} | {y['hoch']} | {'ja, seit ' + y['schon'] if y['schon'] else 'nein'} | {y['erste'] or '–'} | {z(y['verlust'], 1)} % | {z(y['anteil'], 0)} % |" for y in vorwarnung(f.name, taktik, R)]
    t.append(f"\nWarntage: {z(warner.anteil_warnung(f.name, R, p['art'], p['grenze'], p.get('laenge', ''), bis='2012-12-31'), 0)} % bis 2012, "
             f"{z(warner.anteil_warnung(f.name, R, p['art'], p['grenze'], p.get('laenge', ''), von='2013-01-01'), 0)} % 2013–2020.")
    # Pflichtangaben
    y = verschobene_regel(f.name, taktik, R)
    t.append(f"Dieselbe Regel mit {y['n']} Verschiebungen des Warners ({list(zz)[1]}): Calmar in der Mitte {z(y['mitte'])}, mindestens so gut wie echt ({z(y['echt'])}) in {z(100 * y['so_gut'], 1)} %, "
             f"besser als A ({z(y['a'])}) in {z(100 * y['schlaegt_a'], 1)} % der Fälle.")
    s = startmonate(f.name, taktik, R)
    t.append(f"Startmonate 2011-01 bis 2018-01, Ende 2020: Calmar besser als Halten in {s['gate']} von {s['zahl']} (doppelte Kosten {s['gate_doppelte_kosten']}, A {s['gate_a']}), besser als A in {s['gegen_a']}.")
    kh = warner.handel(f.name, R)
    a13, h13 = konto(A, kh, *pruefung.PRUEFEN)["calmar"], halten(kh, *pruefung.PRUEFEN)["calmar"]
    nb = tor["nachbarn"]
    t.append(f"Nachbarn 2013–2020: {sum(n['calmar'] > h13 for n in nb)} von {len(nb)} besser als Halten ({z(h13)}), {sum(n['calmar'] > a13 for n in nb)} besser als A ({z(a13)}): "
             + ", ".join(z(n["calmar"]) for n in nb) + ".")
    for n, q in (("gewählte Regel", taktik), ("A", A)):
        y = vergleich.handelszeit(gewichte(q, kh), kh, *pruefung.PRUEFEN, schwelle(q))
        t.append(f"Handelszeit 2013–2020, {n}: Eröffnung {_k(y['eroeffnung'])}, Schluss desselben Tages {_k(y['schluss'])}, einen Tag später {_k(y['tag_spaeter'])}.")
    for n, (k, von, bis) in list(zz.items())[:2]:
        y = pruefung.vorsprung({m: pruefung.monatsstaende(konto(q, k, von, bis)) for m, q in (("taktik", taktik), ("a", A))}, "a")
        t.append(f"Wie sicher ist der Abstand zu A ({n}, Monate neu gewürfelt)? Mehr Rendite in {z(100 * y['rendite'], 0)} %, kleinerer Rücksetzer in {z(100 * y['dd'], 0)} %, "
                 f"besserer Calmar in {z(100 * y['calmar'], 0)} % der Fälle.")
    for n, q in (("gewählte Regel", taktik), ("A", A)):
        y = vergleich.auftraege(gewichte(q, kh), kh, *pruefung.PRUEFEN, schwelle(q))
        t.append(f"Aufträge pro Jahr 2013–2020, {n}: {z(y['je_jahr'], 0)} (Verkäufe insgesamt {y['verkaeufe']}).")
    # die neun Märkte
    t += ["\n**Die neun Märkte, gewertete Jahre bis 2012 und 2013–2020** (Jahresrendite / größter Rücksetzer / Calmar)\n", "| Markt | Regel bis 2012 | A bis 2012 | Halten bis 2012 | Regel 2013–2020 | A 2013–2020 | Halten 2013–2020 |", "|---|---|---|---|---|---|---|"]
    for k in f.welten(R):
        ab = datum(k.welt.tage[k.welt.start])
        q = [(konto(taktik, k, v_, b_), konto(A, k, v_, b_), halten(k, v_, b_)) for v_, b_ in ((ab, "2012-12-31"), pruefung.PRUEFEN)]
        t.append(f"| {k.name} ab {ab.year} | " + " | ".join(f"{z(y['jahr'], 1)} % / {z(y['dd'], 1)} % / {z(y['calmar'])}" for y in (*q[0], *q[1])) + " |")
    # alle Varianten
    l = alle_varianten(f, R)
    n1, n2 = list(zz)[:2]
    t += [f"\n**Alle {len(l)} Varianten** (Ø Monat / größter Rücksetzer / Calmar, fett = Calmar besser als A)\n", f"| Variante | {n1} | {n2} |", "|---|---|---|"]
    t += [f"| {_name(y['taktik'])} | " + " | ".join(("**{}**" if y["besser"][i] else "{}").format(f"{z(y['monat'][i])} % / {z(y['dd'][i], 1)} % / {z(y['calmar'][i])}") for i in (0, 1)) + " |" for y in l]
    t.append(f"\nBesser als A: {sum(y['besser'][0] for y in l)} in {n1}, {sum(y['besser'][1] for y in l)} in {n2}, {sum(all(y['besser']) for y in l)} in beiden.")
    if platz:
        return "\n".join(t)
    t.append(f"\nSiegel: {'zu' if si is None else 'festgeschrieben ' + si['festgeschrieben'] + ', geöffnet ' + (si['geoeffnet'] or 'nein')}.")
    if si and si["ergebnis"]:
        g = si["ergebnis"]["gates"]
        t.append(f"Ab 2021 (bis {si['ergebnis']['bis']}): {_k(g['ergebnis'])}, Halten {_k(si['ergebnis']['halten'])}, Gates " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in g["gates"].items()) + ".")
    return "\n".join(t)


def _name(taktik: dict) -> str:
    b, p = _warner_teil(taktik)
    return f"{p['art']}{p.get('laenge', '')} {p['grenze']}, " + ("allein" if b == "warner" else f"auf A, Rest {p['rest']} %")
