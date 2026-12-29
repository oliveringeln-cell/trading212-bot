"""Auswertung der Familien mit Frühwarner (Suche 3, gemeinsam/wissen/taktik-suche-3.md): die gewählte Regel gegen Kandidat A.

  python -m sim.suche bericht marktbreite | kreditklima | angstkurve [--platz 1]

„Besser als A“ steht seit der Anmeldung fest: höherer Calmar als A in 2013–2020 (SXRV.DE) UND in der längsten Zeit, die der Warner
hergibt (Nasdaq in Euro aus Indexdaten). A wird dafür über genau dieselben Tage gerechnet. Bei der Marktbreite dazu die Gegenprobe nur
mit den Jahren, in denen genug Aktien Kurse haben (ab 2003 mehr als 50 %, ab 2008 mehr als 60 % der Mitglieder).
Alles hier ist Beschreibung. Auswahl, Gates und Zufallsproben laufen über dieselben Befehle wie bei den Familien A bis E.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from sim.suche import breite, daten, protokoll, pruefung, rechner, siegel, vergleich, warner
from sim.suche.bausteine import _warnung, aus_json, gewichte, kurz, schwelle
from sim.suche.bericht import GATE_NAMEN, z
from sim.suche.daten import datum, tag
from sim.suche.mutation import raster
from sim.suche.suche import SAAT, durchlauf
from sim.suche.vergleich import A

ECHT = "2013–2020, SXRV.DE"
KRISEN = [("März 2000–März 2003", "2000-03-01", "2003-03-31"), ("Okt. 2007–März 2009", "2007-10-01", "2009-03-31"), ("Feb.–April 2020", "2020-02-01", "2020-04-30")]
PAUSE, NACHLAUF = 20, 6         # weniger als 20 Handelstage ohne Warnung: dieselbe Warnzeit. Sie zählt bis 6 Handelstage nach der letzten Warnung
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


def alle_verschoben(f, R: dict, n: int = 1000) -> dict:
    """Nachträglich ergänzt, entscheidet nichts: Wie oft schlägt A irgendeine Variante der Familie, wenn der Warner zur falschen Zeit warnt?
    Je Verschiebung (gezogen wie in der Verschiebe-Probe, aber mit anderem Startwert) werden alle Varianten in beiden Zeiträumen aus „besser als A“ gerechnet.
    Gemessen wird der Calmar geteilt durch den von A, für „beide“ zählt der schlechtere der zwei Zeiträume. So ist die Auswahl aus allen
    Varianten eingerechnet, und verglichen wird genau das, worum es geht. Die amtliche Probe vergleicht dagegen Werte über neun Märkte."""
    V = warner.Verschoben(f.name, R, "verschiebung")
    taktiken, orte = [t for r in f.raeume for t in raster(r)], []
    for k, von, bis in list(zeiten(f.name, R).values())[:2]:
        w, s = k.welt, rechner.zeitraum(k.welt.tage, von, bis)
        if any(len(x) != V.ab + V.n for x, _ in w.warner.values()):
            raise ValueError("Warner-Reihen verschieden lang")
        orte.append((k, s, dict(w.warner), pruefung._calmar(konto(A, k, von, bis)), (w.tage[s.stop - 1] - w.tage[s.start]) / 365.25))
    h = np.array([schwelle(t) for t in taktiken])

    def verhaeltnis(ordnung=None):                                             # ohne Ordnung: die echten Reihen
        out = []
        for k, s, echt, a, jahre in orte:
            w = k.welt
            for name, (x, karte) in echt.items():
                w.warner[name] = x if ordnung is None else np.concatenate([np.full(V.ab, np.nan), x[V.ab:][ordnung]]), karte
                w.cache.pop(("warner", name), None)
            W = np.stack([gewichte(t, k)[s, k.kern] for t in taktiken], 1)[:, None, :, None]
            e = np.concatenate([np.ones((1, len(taktiken))), rechner.lauf(w.on[s][:, None, [k.kern]], w.idt[s][:, None, [k.kern]], W, h)[0][:, 0]])
            c = (e[-1] ** (1 / jahre) - 1) / np.maximum((1 - e / np.maximum.accumulate(e, 0)).max(0), 1e-9)
            out.append(1 + (c - a) / abs(a))                                   # für a > 0 genau c / a
        return np.stack(out, 1)                                                # (Varianten, 2)

    def kurzfassung(q):
        return np.array([*q.max(0), q.min(1).max(), (q > 1).all(1).sum()])     # beste je Zeitraum, beste in beiden, Zahl der Varianten über A in beiden

    z = np.stack([kurzfassung(verhaeltnis(V.ordnung(np.random.default_rng([SAAT, i, 4])))) for i in range(n)])
    echt = kurzfassung(verhaeltnis())
    p = [(1 + int((z[:, j] >= echt[j]).sum())) / (1 + n) for j in range(4)]
    return dict(n=n, echt=echt.tolist(), p=p, mitte=np.median(z, 0).tolist(), mindestens_eine=float((z[:, 3] > 0).mean()))


def startmonate(gruppe: str, taktik: dict, R: dict) -> dict:
    """Start in jedem Monat von Januar 2011 bis Januar 2018, Ende immer Dezember 2020: gegen Halten (das Gate) und gegen A."""
    k = warner.handel(gruppe, R)
    t, a = (vergleich.startmonate(k, x, "2011-01", "2018-01", pruefung.PRUEFEN[1]) for x in (taktik, A))
    m = t["je_start"]
    return dict(zahl=t["zahl"], gate=t["gate"], gate_doppelte_kosten=t["gate_doppelte_kosten"], gate_a=a["gate"],
                gegen_a=sum(m[i][0] > a["je_start"][i][0] for i in m))


def vorwarnung(gruppe: str, taktik: dict, R: dict) -> list[dict]:
    """Was hat der Warner am Hoch des Nasdaq vor den großen Abstürzen gesagt, wann hat er im Jahr davor zuletzt gewarnt, und wann kam die
    erste Warnung danach? „Am Hoch“ = die Entscheidung am Handelstag danach, erst da ist der Schluss des Hoch-Tags bekannt.
    vorher, nachher: (Stand des Warners im Mittel, Bewegung des Nasdaq in %) im halben Jahr vor und im Jahr nach dem Hoch, höchstens bis Ende 2020."""
    k = warner.maerkte(gruppe, R)[1]                                           # Nasdaq in Dollar, eigener Kalender
    w, p, out = k.welt, _warner_teil(taktik)[1], []
    warnt, c = _warnung(p, k)[0], w.sig[0][0]
    werte, karte = w.warner[p["art"] + str(p.get("laenge", ""))]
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
        davor, e = np.flatnonzero(warnt[i - 252:i + 1]), min(i + 252, w.T - 1)
        out.append(dict(name=name, hoch=str(datum(w.tage[i]).date()), schon=str(datum(w.tage[seit]).date()) if an else None,
                        davor=str(datum(w.tage[i - 252 + davor[-1]]).date()) if len(davor) else None,
                        erste=None if j is None else str(datum(w.tage[j]).date()), verlust=None if j is None else 100 * float(c[j - 1] / c[i] - 1),
                        anteil=100 * float(warnt[i + 1:b].mean()), vorher=(float(werte[karte[i - 125:i + 1]].mean()), 100 * float(c[i] / c[i - 126] - 1)),
                        nachher=(float(werte[karte[i + 1:e + 1]].mean()), 100 * float(c[e] / c[i] - 1))))
    return out


def warntage(gruppe: str, taktik: dict, R: dict) -> dict:
    """Nachträglich ergänzt, entscheidet nichts: Was war an Warntagen los? Je Zeitraum aus „besser als A“ (nur die ersten zwei):
      anteil      Warntage in %
      a_draussen  an so viel % der Warntage war das Soll von A ohnehin 0
      danach      {20: (nach Warntagen, nach den übrigen), 120: ...}  Bewegung des Nasdaq in den nächsten Handelstagen, Mittel in %
      warnzeiten  [(erster Tag, letzter Tag, Warntage, Abstand zu A in %)]  so viel mehr oder weniger als A wurde in dieser Zeit aus dem Konto
      uebrige, gesamt   derselbe Abstand außerhalb aller Warnzeiten und insgesamt"""
    out, p = {}, _warner_teil(taktik)[1]
    for name, (k, von, bis) in list(zeiten(gruppe, R).items())[:2]:
        w, s = k.welt, rechner.zeitraum(k.welt.tage, von, bis)
        warnt, (c, karte) = _warnung(p, k)[0][s], w.sig[k.kern]
        x, danach = c[karte[s.start:]], {}                                     # Schlusskurse, die am jeweiligen Handelstag bekannt waren
        for n in (20, 120):
            y = 100 * (x[n:] / x[:-n] - 1)
            m = warnt[:len(y)]
            y = y[:len(m)]
            danach[n] = float(y[m].mean()) if m.any() else float("nan"), float(y[~m].mean())
        b, a = (konto(q, k, von, bis)["_konto"] for q in (taktik, A))
        stand = np.concatenate([[1.0], b / a])                                 # stand[i] = Konto der Regel geteilt durch das von A am Abend VOR Tag i
        zz = []
        for i in np.flatnonzero(warnt):
            if zz and i - zz[-1][1] - 1 < PAUSE:
                zz[-1][1] = i
            else:
                zz.append([i, i])
        wz = [(i, j, float(stand[min(j + NACHLAUF + 1, len(warnt))] / stand[i])) for i, j in zz]
        d = lambda i: str(datum(w.tage[s][i]).date())
        out[name] = dict(anteil=100 * float(warnt.mean()), a_draussen=100 * float((gewichte(A, k)[s, k.kern][warnt] == 0).mean()) if warnt.any() else float("nan"), danach=danach,
                         warnzeiten=[(d(i), d(j), int(warnt[i:j + 1].sum()), 100 * (q - 1)) for i, j, q in wz],
                         uebrige=100 * float(stand[-1] / np.prod([q for *_, q in wz]) - 1), gesamt=100 * float(stand[-1] - 1))
    return out


def andere_listen(f, taktik: dict, R: dict) -> list[dict]:
    """Nachträglich ergänzt, nur für die Marktbreite, entscheidet nichts: dieselbe Suche auf echten Daten mit absichtlich anderen Mitgliederlisten.
    Die Liste ist vor 2007 lückenhaft (breite.py). Hinge das Urteil an diesen Lücken, sähe man es hier."""
    echt, zu, out = breite.lade(R["sp500"].tage), protokoll.lade(f.name, "zufall") or {}, []
    ze = breite.mitgliedszeiten(*breite.mitgliederliste())
    nur = lambda x: breite.maske(ze[x], echt.tage, echt.symbole)
    ohne_tag = ze["start"].isna() & ze["ende"].notna()
    listen = {"wie gerechnet": echt.mitglied, "ohne die Firmen, deren Aufnahmetag fehlt": echt.mitglied & ~nur(ohne_tag), "nur heutige Mitglieder, ab ihrer Aufnahme": nur(ze["ende"].isna()),
              "alle Firmen mit Kursen, immer": np.ones_like(echt.mitglied)}
    ab = echt.tage >= tag(breite.AB)
    vorher, normal = breite._CACHE["titel"], breite.kennzahlen(echt.bewegung, echt.da, echt.mitglied)["breite200"][ab]
    try:
        for name, m in listen.items():
            breite._CACHE["titel"] = replace(echt, mitglied=m)
            wert, ba = durchlauf(f, R, None)["statistik"], list(besser_als_a(f.name, taktik, R).values())[:2]
            b = breite.kennzahlen(echt.bewegung, echt.da, m)["breite200"][ab]
            out.append(dict(name=name, titel=float((m & echt.da)[ab].sum(1).mean()), anders=float(np.nanmean(np.abs(b - normal))), wert=wert,
                            so_gut={n: float(np.mean([y["statistik"] >= wert for y in x["laeufe"]])) for n, x in zu.items() if n in ART}, calmar=[(x[0], x[1]) for x in ba],
                            beide=sum(all(v["besser"]) for v in alle_varianten(f, R))))
    finally:
        breite._CACHE["titel"] = vorher
    return out


# ---------------------------------------------------------------------------
def _k(k: dict) -> str:
    return f"{z(k['monat'])} % / {z(k['dd'], 1)} % / {z(k['calmar'])}"


def _zeile(*felder) -> str:
    return "| " + " | ".join(str(x) for x in felder) + " |"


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
    t += ["\n**Was sagte der Warner am Hoch?** (Nasdaq in Dollar)\n",
          _zeile("Absturz", "Hoch", "Warnung schon am Hoch?", "zuletzt im Jahr davor", "erste Warnung danach", "Nasdaq da schon", "Warnung an so viel % der Tage bis zum Ende",
                 "halbes Jahr davor: Warner im Mittel, Nasdaq", "Jahr danach: Warner im Mittel, Nasdaq"), "|" + "---|" * 9]
    t += [_zeile(y["name"], y["hoch"], "ja, seit " + y["schon"] if y["schon"] else "nein", y["davor"] or "nie", y["erste"] or "–", f"{z(y['verlust'], 1)} %", f"{z(y['anteil'], 0)} %",
                 *(f"{z(y[n][0], 1)}, {z(y[n][1], 0)} %" for n in ("vorher", "nachher"))) for y in vorwarnung(f.name, taktik, R)]
    t.append(f"\nWarntage: {z(warner.anteil_warnung(f.name, R, p['art'], p['grenze'], p.get('laenge', ''), bis='2012-12-31'), 0)} % bis 2012, "
             f"{z(warner.anteil_warnung(f.name, R, p['art'], p['grenze'], p.get('laenge', ''), von='2013-01-01'), 0)} % 2013–2020.")
    y = warntage(f.name, taktik, R)
    q = list(y.values())
    t += ["\n**Was war an Warntagen los?** (nachträglich ergänzt, entscheidet nichts)\n", _zeile("", *y), "|" + "---|" * (len(y) + 1),
          _zeile("Warntage", *(f"{z(v['anteil'], 0)} %" for v in q)),
          _zeile("Soll von A war da ohnehin 0", *(f"an {z(v['a_draussen'], 0)} % der Warntage" for v in q)),
          *(_zeile(f"Nasdaq in den {n} Handelstagen nach einem Warntag (nach den übrigen Tagen)", *(f"{z(v['danach'][n][0], 1)} % ({z(v['danach'][n][1], 1)} %)" for v in q)) for n in (20, 120)),
          _zeile("Warnzeiten, davon besser / schlechter als A", *(f"{len(v)}, {sum(w[3] > 0.05 for w in v)} / {sum(w[3] < -0.05 for w in v)}" for v in (x_["warnzeiten"] for x_ in q))), ""]
    t += [f"Größter Abstand zu A, {n}: " + ", ".join(f"{w[0]} bis {w[1]} {z(w[3], 1)} %" for w in sorted(v["warnzeiten"], key=lambda w: -abs(w[3]))[:8])
          + f". Außerhalb der Warnzeiten {z(v['uebrige'], 1)} %, insgesamt {z(v['gesamt'], 1)} %." for n, v in y.items()]
    if f.name == "marktbreite" and not platz:
        t += ["\n**Hängt das Ergebnis an der Mitgliederliste?** Dieselbe Suche mit absichtlich anderen Listen (nachträglich ergänzt, entscheidet nichts)\n",
              _zeile("Liste", "Firmen im Mittel", "Anteil über dem 200-Tage-Durchschnitt anders um", "Zufallssuchen, die mindestens so gut sind wie die beste Variante",
                     *(f"gewählte Regel gegen A, {n}" for n in list(zz)[:2]), "Varianten besser als A in beiden"), "|" + "---|" * 7]
        t += [_zeile(v["name"], z(v["titel"], 0), f"{z(v['anders'], 1)} Punkte", ", ".join(f"{ART[n].split(' (')[0]} {z(100 * w, 0)} %" for n, w in v["so_gut"].items()),
                     *(f"{z(w[0])} / {z(w[1])}" for w in v["calmar"]), v["beide"]) for v in andere_listen(f, taktik, R)] + [""]
    # Pflichtangaben
    y = verschobene_regel(f.name, taktik, R)
    t.append(f"Dieselbe Regel mit {y['n']} Verschiebungen des Warners ({list(zz)[1]}): Calmar in der Mitte {z(y['mitte'])}, mindestens so gut wie echt ({z(y['echt'])}) in {z(100 * y['so_gut'], 1)} %, "
             f"besser als A ({z(y['a'])}) in {z(100 * y['schlaegt_a'], 1)} % der Fälle.")
    y = alle_verschoben(f, R)
    t.append(f"Nachträglich ergänzt, entscheidet nichts: Von allen Varianten schlagen {z(y['echt'][3], 0)} A in beiden Zeiträumen. Mit {y['n']} Verschiebungen des Warners schafft das mindestens eine in "
             f"{z(100 * y['mindestens_eine'], 0)} % der Fälle. Bester Calmar einer Variante geteilt durch den von A: " + ", ".join(
                 f"{n} {z(y['echt'][j])} (zur falschen Zeit mindestens so gut in {z(100 * y['p'][j], 1)} %)" for j, n in enumerate((*list(zz)[:2], "in beiden zugleich"))) + ".")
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
