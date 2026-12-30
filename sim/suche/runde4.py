"""Auswertung der Branchen-Familien (Suche 4, gemeinsam/wissen/taktik-suche-4.md).

  python -m sim.suche bericht branchen_rotation [--platz 1]        auch: branchen_geteilt

Jede Tabelle zeigt dieselben Vergleichszeilen: Kandidat A auf dem Nasdaq (soweit es ihn gibt), A auf dem US-Gesamtmarkt, den Gesamtmarkt halten und
alle Branchen zu gleichen Teilen halten. Bei Familie K kommen dazu: nur die Branchen-Rotation, Nasdaq und alle Branchen gleich, Kandidat D.
„Besser als A“ steht seit der Anmeldung fest: höherer Calmar als A auf dem Nasdaq 2013–2020 mit echten ETFs UND 1972–2020 im Nachbau. Alles hier ist
Beschreibung. Auswahl, Gates und Zufallsproben laufen über die Befehle suche, pruefen, zufall.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from sim.suche import branchen, daten, geteilt, protokoll, pruefung, rechner, siegel, vergleich
from sim.suche.bausteine import aus_json, gewichte, kurz, nutzt, schwelle
from sim.suche.bericht import GATE_NAMEN, z
from sim.suche.branchen import BRANCHEN, S
from sim.suche.daten import datum
from sim.suche.mutation import raster
from sim.suche.suche import SAAT
from sim.suche.vergleich import A
from sim.suche.welten import Korb, anleger_de, handel_einzeln, handelswelt
from sim.suche.wertung import Pruefstand
from sim.suche.zufall import p_wert

ECHT, EURO, LERN, GANZ, LERN_K = "2013–2020, echte ETFs", "1972–2020, Nachbau in Euro", "Juli 1927–2012, Lernen", "Juli 1927–2020", "1973–2012, Lernen"
D = {"geteilt": {"anteil": 70, "monate": (6,), "anzahl": 2}, "schwelle": {"punkte": 5}}           # Kandidat D, Regeltext: taktik-suche-2.md
KRISEN = pruefung.KRISEN[:-1]                                  # ohne 2022
JAHRZEHNTE = [("1927–1939", "1927-07-01", "1939-12-31")] + [(f"{j}–{j + 9}", f"{j}-01-01", f"{j + 9}-12-31") for j in range(1940, 2010, 10)] + [("2010–2020", "2010-01-01", "2020-12-31")]
JAHRZEHNTE_K = [("1973–1979", "1973-01-01", "1979-12-31"), *JAHRZEHNTE[-4:]]
ZIEHUNGEN = 1000                                               # für vorsprung_vor_a
ART = {"zufall": "4-Wochen-Stücke", "zusatzprobe": "12-Wochen-Stücke", "zufallswahl": "zufällig gewählte Branchen", "lossuche": "ganze Suche mit Los statt Stärke (nur Info)"}


@dataclass
class Zeit:
    """Ein Zeitraum mit den Welten für die Regel, die Branchen, A auf dem Nasdaq (oder None), A auf dem Gesamtmarkt und D (nur K)."""
    regel: Korb
    branchen: Korb
    nasdaq: Korb | None
    markt: Korb
    von: object
    bis: str
    d: Korb | None = None


def zeiten(f, R: dict) -> dict[str, Zeit]:
    lang, alle = Korb(branchen.welt_french(R)), Korb(anleger_de(R))
    de = Korb(alle.welt, ohne=("sp500", "dax", "gold", "anleihen"))
    ab72 = datum(de.welt.tage[de.welt.start])                  # derselbe erste Tag wie in den Berichten zu A und D (April 1972)
    if f.name == "branchen_geteilt":
        k = f.welten(R)[0]
        return {ECHT: _echt(f, R, *pruefung.PRUEFEN), EURO: Zeit(k, lang, de, lang, ab72, "2020-12-31", alle), LERN_K: Zeit(k, lang, de, lang, "1973-01-01", "2012-12-31", alle)}
    return {ECHT: _echt(f, R, *pruefung.PRUEFEN), EURO: Zeit(lang, lang, de, lang, ab72, "2020-12-31"),
            LERN: Zeit(lang, lang, None, lang, branchen.WERTUNG_AB, "2012-12-31"), GANZ: Zeit(lang, lang, None, lang, branchen.WERTUNG_AB, "2020-12-31")}


def _echt(f, R: dict, von, bis) -> Zeit:
    """Alles mit echten ETFs."""
    return Zeit(f.handel(R), branchen.handel(R), handel_einzeln(R, "nasdaq"), handel_einzeln(R, "sp500"), von, bis, Korb(handelswelt(R)))


def konto(taktik: dict, korb: Korb, von, bis, faktor: float = 1.0) -> dict:
    return pruefung.konto(gewichte(taktik, korb), korb, von, bis, schwelle(taktik), rechner.KOSTEN * faktor)


def halten(korb: Korb, ks: list[int], von, bis) -> dict:
    return pruefung.konto(pruefung.fest(korb, ks), korb, von, bis, 0.0)


def regelname(taktik: dict) -> str:
    return "A und Branchen" if geteilt.NAME in taktik else "Branchen-Rotation"


def vergleichszeilen(taktik: dict, t: Zeit) -> dict[str, dict | None]:
    """Die Zeilen, die in jeder Tabelle stehen, zuerst die Regel selbst."""
    b, geteiltes = t.branchen, geteilt.NAME in taktik
    out = {regelname(taktik): konto(taktik, t.regel, t.von, t.bis)}
    if geteiltes:
        out["nur Branchen-Rotation"] = konto(geteilt.branchen_teil(taktik[geteilt.NAME]), b, t.von, t.bis)
    out.update({"A auf dem Nasdaq": t.nasdaq and konto(A, t.nasdaq, t.von, t.bis), "A auf dem US-Gesamtmarkt": konto(A, t.markt, t.von, t.bis),
                "Gesamtmarkt halten": halten(b, [b.kern], t.von, t.bis), "alle Branchen gleich halten": halten(b, [k for k, c in enumerate(b.welt.klassen) if c == "branche"], t.von, t.bis),
                "Nasdaq halten": t.nasdaq and halten(t.nasdaq, [t.nasdaq.kern], t.von, t.bis)})
    if geteiltes:
        out.update({"Nasdaq und alle Branchen gleich halten": halten(t.regel, nutzt(taktik, t.regel), t.von, t.bis), "Kandidat D": konto(D, t.d, t.von, t.bis)})
    return out


def versiegelt(f, taktik: dict, R: dict) -> dict:
    """Alles, was der Bericht über die Zeit ab 2021 braucht, in der einen erlaubten Rechnung beim Öffnen des Siegels: Ein zweites Mal gibt es nicht."""
    t = _echt(f, R, *pruefung.VERSIEGELT)
    v = vergleichszeilen(taktik, t)
    if geteilt.NAME not in taktik:                             # D steht nur bei K in jeder Tabelle. Sein Siegel ist seit Suche 2 offen
        v["Kandidat D"] = konto(D, t.d, t.von, t.bis)
    W, h = gewichte(taktik, t.regel), schwelle(taktik)
    return dict(vergleich={n: pruefung.ohne_verlauf(k) for n, k in v.items()}, verlaeufe={n: pruefung.monatsstaende(k) for n, k in v.items()},
                startmonate={n: vergleich.startmonate(k, x, "2021-01", "2024-01", t.bis) for n, k, x in ((regelname(taktik), t.regel, taktik), ("A auf dem Nasdaq", t.nasdaq, A))},
                handelszeit={n: pruefung.ohne_verlauf(k) for n, k in vergleich.handelszeit(W, t.regel, t.von, t.bis, h).items()},
                anderer_tag={str(n + 1): pruefung.ohne_verlauf(k) for n, k in anderer_tag(taktik, t).items()},
                auswahl=auswahl_allein(taktik, t.regel, [("ab 2021", *pruefung.VERSIEGELT)])[0],
                auftraege={a: b for a, b in vergleich.auftraege(W, t.regel, t.von, t.bis, h).items() if a != "konto"},
                tiefste={n: tiefste(k) for n, k in v.items()}, depot=depot(taktik, t.regel, t.von, t.bis), ohne_eine={n: pruefung.ohne_verlauf(k) for n, k in ohne_eine(taktik, t).items()})


def besser_als_a(taktik: dict, zz: dict[str, Zeit]) -> dict:
    """Zeitraum -> (Calmar der Regel, Calmar von A, besser?)."""
    out = {}
    for n in (ECHT, EURO):
        t = zz[n]
        x, a = pruefung._calmar(konto(taktik, t.regel, t.von, t.bis)), pruefung._calmar(konto(A, t.nasdaq, t.von, t.bis))
        out[n] = (x, a, bool(x > a))
    return out


def ohne_koennen(taktik: dict, R: dict, zu: dict) -> list[dict]:
    """Was bekämen Regeln, die gar nicht auswählen, in denselben Proben? Bewertet eine Probe die Auswahl oder nur den Filter (bei K: oder nur A)?
    Die erste hat Filter, Gewichtung und Bremse der gewählten Regel, nimmt aber alle zugelassenen Branchen (jede ein Zehntel, ohne Handelsschwelle, sonst
    würden so kleine Plätze nie gekauft). Bei K läuft daneben Teil A, und es gibt eine Zeile nur mit A. Alle bekommen denselben Abzug für frei wählbare
    Zahlen wie die gewählte Regel. Die letzte ist das Halten selbst: Wert 0, denn die Formel misst den Mehrwert gegen das Halten.
    Je Probe: Anteil der Zufalls-Ergebnisse, die mindestens so gut sind, gerechnet wie der p-Wert."""
    fassungen, regeln = (("mit Kosten", rechner.KOSTEN), ("ohne Kosten", 0.0)), {}
    if geteilt.NAME in taktik:
        p, k = taktik[geteilt.NAME], geteilt.lernkorb(R)[0]
        i = branchen.monatstage(k.welt)
        alle = branchen.auswahl({**p, "anzahl": len(BRANCHEN)}, k, i)[1][:, None]
        for name, W, h in (("A und alle Branchen gleich, derselbe Filter", geteilt.zusammen(k, p["anteil"] / 100, i, alle, 0.0)[:, 0], 0.0), ("nur Kandidat A", gewichte(A, k), schwelle(A))):
            regeln[name] = {}
            for fassung, kosten in fassungen:
                stand = Pruefstand([k], kosten=kosten)
                E = rechner.lauf(k.welt.on[:, None], k.welt.idt[:, None], W[:, None, None], h, kosten)[0][:, 0]
                regeln[name][fassung] = float(stand.wert(branchen.zellen(stand, E), [taktik], nur_lernen=False)[0])
        halten_ = "immer halten, Nasdaq und alle zehn gleich"
    else:
        k, name, halten_ = branchen.lernkorb(R)[0], "alle Branchen gleich, derselbe Filter", "immer halten, alle zehn gleich"
        alle = {"branchen": {**taktik["branchen"], "anzahl": len(BRANCHEN)}, "takt": taktik["takt"], "schwelle": {"punkte": 0}}
        regeln[name] = {}
        for fassung, kosten in fassungen:
            stand = branchen.Monatsstand([k], kosten)
            regeln[name][fassung] = float(stand.wert(stand.zellwerte([alle]), [taktik], nur_lernen=False)[0])
    return anteile({**regeln, halten_: {"mit Kosten": 0.0, "ohne Kosten": 0.0}}, zu)


def vorsprung_vor_a(taktik: dict, zz: dict[str, Zeit], n: int | None = None, stueck: int = 50) -> dict:
    """Nur für K und nur zur Information: Passt die Probe zur Idee? (neue Regel in suchregeln.md, eingebaut vor der ersten Rechnung von K)
    Die drei Proben messen den Wert des ganzen Kontos. K soll aber besser sein als A allein. Deshalb hier der Calmar geteilt durch den von A, es zählt der
    schlechtere der zwei Zeiträume aus „besser als A“. Wie oft ist er mit zufällig gewählten statt der stärksten Branchen mindestens so hoch? Gleiche Tage,
    gleicher Einsatz, Teil A unverändert, und in einem Monat gilt in beiden Zeiträumen dasselbe Los. Daneben Regeln ohne Können in derselben Rechnung."""
    n, p, ohne = n or ZIEHUNGEN, taktik[geteilt.NAME], ("A unverändert", "A und alle Branchen gleich, derselbe Filter", "Nasdaq halten")
    fassungen, q = {"mit Kosten": rechner.KOSTEN, "ohne Kosten": 0.0}, {"mit Kosten": [], "ohne Kosten": []}
    los = np.random.default_rng([SAAT, 8]).random((50 * 12, n, zz[ECHT].regel.welt.K))         # je Monat ab Januar 1971
    for name in (ECHT, EURO):
        t = zz[name]
        w, i, s = t.regel.welt, branchen.monatstage(t.regel.welt), rechner.zeitraum(t.regel.welt.tage, t.von, t.bis)
        kal, (gut, W) = daten.kalender(w.tage[i]), branchen.auswahl(p, t.regel, i)
        Z = np.concatenate([W[:, None], branchen.losen(gut, W, n, None, los[(kal.year - 1971) * 12 + kal.month - 1])], axis=1)      # zuerst die echte Regel
        alle = geteilt.zusammen(t.regel, p["anteil"] / 100, i, branchen.auswahl({**p, "anzahl": len(BRANCHEN)}, t.regel, i)[1][:, None], 0.0)[:, 0]
        jahre, c = (w.tage[s.stop - 1] - w.tage[s.start]) / 365.25, {a: [] for a in fassungen}
        for ab in range(0, n + 1, stueck):
            X = geteilt.zusammen(t.regel, p["anteil"] / 100, i, Z[:, ab:ab + stueck])
            X = np.stack([pruefung._erste_zeile(X[:s.stop, v], s.start) for v in range(X.shape[1])], axis=1)
            for a, kosten in fassungen.items():
                e = np.concatenate([np.ones((1, X.shape[1])), rechner.lauf(w.on[s][:, None], w.idt[s][:, None], X[:, None], 0.0, kosten)[0][:, 0]])
                c[a].append((e[-1] ** (1 / jahre) - 1) / np.maximum((1 - e / np.maximum.accumulate(e, 0)).max(0), 1e-9))
        for a, kosten in fassungen.items():
            c_a, c_alle, c_halten = (pruefung._calmar(pruefung.konto(X, k, t.von, t.bis, h, kosten)) for X, k, h in (
                (gewichte(A, t.nasdaq), t.nasdaq, schwelle(A)), (alle, t.regel, 0.0), (pruefung.fest(t.nasdaq, [t.nasdaq.kern]), t.nasdaq, 0.0)))
            q[a].append(1 + (np.concatenate([[c_a, c_alle, c_halten], *c[a]]) - c_a) / abs(c_a))      # für c_a > 0 genau Calmar durch Calmar von A
    out, m = {}, len(ohne)
    for a, x in q.items():
        y = np.min(x, axis=0)
        out[a] = dict(echt=float(y[m]), je_zeit=[float(v[m]) for v in x], p=p_wert(y[m], y[m + 1:]), mitte=float(np.median(y[m + 1:])), ueber_a=float((y[m + 1:] > 1).mean()),
                      ohne={r: dict(wert=float(y[j]), p=p_wert(y[j], y[m + 1:])) for j, r in enumerate(ohne)}, werte=y[m + 1:].tolist())
    return dict(n=n, p=max(x["p"] for x in out.values()), fassungen=out)


def anteile(regeln: dict, zu: dict) -> list[dict]:
    """regeln: Name -> Wert mit und ohne Kosten. Wie viele Zufalls-Ergebnisse jeder Probe sind mindestens so gut? Oben die gewählte Regel."""
    fassungen, suchen = zu.get("zufallswahl", {}).get("fassungen", {}), [a for a in ("zufall", "zusatzprobe", "lossuche") if a in zu]
    out = [dict(name="gewählte Regel", wert=None, p={**{a: zu[a]["p"] for a in suchen}, **{f"zufallswahl, {a}": y["p"] for a, y in fassungen.items()}})]
    for name, w in regeln.items():
        out.append(dict(name=name, wert=w["mit Kosten"], p={**{a: p_wert(w["mit Kosten"], [x["statistik"] for x in zu[a]["laeufe"]]) for a in suchen},
                                                            **{f"zufallswahl, {a}": p_wert(w[a], y["werte"]) for a, y in fassungen.items()}}))
    return out


def alle_varianten(f, zz: dict[str, Zeit]) -> list[dict]:
    """Jede Variante der Familie 2013–2020, 1972–2020 und auf „Lernen“."""
    out = []
    for t in (t for r in f.raeume for t in raster(r)):
        k = {n: konto(t, q.regel, q.von, q.bis) for n, q in zz.items() if n != GANZ}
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


def depot(taktik: dict, korb: Korb, von, bis) -> dict[str, dict]:
    """Entscheidungstag -> {Branche: Anteil am Branchen-Teil in %}. Leer = alles bar."""
    w, i = korb.welt, branchen.monatstage(korb.welt)
    s = rechner.zeitraum(w.tage, von, bis)
    i = i[(i >= s.start) & (i < s.stop)]
    W = branchen.auswahl(branchen_knoepfe(taktik), korb, i)[1]
    return {str(datum(w.tage[j]).date()): {w.rollen[k]: round(100 * float(x[k]), 1) for k in np.argsort(-x, kind="stable") if x[k] > 0} for j, x in zip(i, W)}


def tiefste(k: dict, n: int = 3) -> list[dict]:
    """Die n tiefsten Rücksetzer: letzter Tag am alten Hoch, Tag am Tief, erster Tag wieder oben (None = bis zum Ende nicht)."""
    e, t = np.concatenate([[1.0], k["_konto"]]), np.concatenate([[k["_tage"][0] - 1], k["_tage"]])
    dd = e / np.maximum.accumulate(e) - 1
    kanten = np.flatnonzero(np.diff(np.concatenate([[False], dd < 0, [False]]).astype(int))).reshape(-1, 2)          # Abschnitte unter dem alten Hoch
    name = lambda j: str(datum(t[j]).date())
    out = [dict(dd=100 * float(dd[a:b].min()), hoch=name(a - 1), tief=name(a + int(dd[a:b].argmin())), wieder=name(b) if b < len(e) else None) for a, b in kanten]
    return sorted(out, key=lambda x: x["dd"])[:n]


def anderer_tag(taktik: dict, t: Zeit, verschoben=(0, 5, 10, 15)) -> dict[int, dict]:
    """Hängt das Ergebnis daran, dass die Branchen genau am ersten Handelstag des Monats drankommen?"""
    w, p = t.regel.welt, branchen_knoepfe(taktik)
    i, out = branchen.monatstage(w), {}
    for n in verschoben:
        j = i[i + n < w.T] + n
        Z = branchen.auswahl(p, t.regel, j)[1]
        if geteilt.NAME in taktik:
            W = geteilt.zusammen(t.regel, p["anteil"] / 100, j, Z[:, None])[:, 0]
        else:
            W = np.full((w.T, w.K), np.nan)
            W[0], W[j] = 0.0, Z
        out[n] = pruefung.konto(W, t.regel, t.von, t.bis, schwelle(taktik))
    return out


def branchen_knoepfe(taktik: dict) -> dict:
    return taktik.get(geteilt.NAME) or taktik["branchen"]


def ohne_eine(taktik: dict, t: Zeit) -> dict[str, dict]:
    """Hängt das Ergebnis an einer einzigen Branche? Jede fehlt einmal."""
    return {n: konto(taktik, Korb(t.regel.welt, ohne=(n,)), t.von, t.bis) for n in BRANCHEN}


def auswahl_allein(taktik: dict, korb: Korb, zeiten: list, n: int = 250) -> list[dict]:
    """Was brachte die Auswahl allein? Jahresrendite der Regel gegen die Mitte von n zufälligen Auswahlen mit gleichen Tagen und gleichem Einsatz, beides ohne
    Kosten. Bei K läuft Teil A in beiden unverändert mit. zeiten: (Name, von, bis)."""
    w, p = korb.welt, branchen_knoepfe(taktik)
    i = branchen.monatstage(w)
    gut, W = branchen.auswahl(p, korb, i)
    Z = np.concatenate([W[:, None], branchen.losen(gut, W, n, np.random.default_rng([SAAT, 6]))], axis=1)
    if geteilt.NAME in taktik:
        E = rechner.lauf(w.on[:, None], w.idt[:, None], geteilt.zusammen(korb, p["anteil"] / 100, i, Z)[:, None], 0.0, 0.0)[0][:, 0]
    else:
        E = rechner.lauf_selten(w.on, w.idt, i, Z, schwelle(taktik), 0.0)[0]
    out = []
    for name, von, bis in zeiten:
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
    p = branchen_knoepfe(taktik)
    return (f"{p['anteil']} % nach A, {100 - p['anteil']} % Branchen: " if geteilt.NAME in taktik else "") + (
        f"{p['anzahl']} Plätze, Rückblick {'/'.join(map(str, p['monate']))}, Filter {p['filter']}, {'gleich groß' if p['gewichtung'] == 'gleich' else 'nach Schwankung'}, "
        f"Bremse {p['bremse']}")


def _proben(zu: dict | None, wert: float, ohne: list[dict]) -> list[str]:
    """Ergebnis der Zufallsproben und, was Regeln ohne Können dort bekämen."""
    t = []
    for n, y in (zu or {}).items():
        if n == "zufallswahl":
            t += [f"- {ART[n]}, {a}: p = {z(100 * v['p'], 2)} % aus {y['n']} Ziehungen (echt {z(v['echt'])}, Zufall Mitte {z(v['mitte'])}, 95-%-Marke {z(v['p95'])}, höchster {z(v['hoechster'])})"
                  for a, v in y["fassungen"].items()]
        else:
            t.append(f"- {ART[n]}: p = {z(100 * y['p'], 2)} % aus {y['n']} Suchen (echt {z(y['echt'])}, Zufall Mitte {z(y['mitte'])}, 95-%-Marke {z(y['p95'])}, höchster {z(y['hoechster'])})")
    if ohne:
        spalten = list(ohne[0]["p"])
        t += ["\n**Was bekäme eine Regel ohne Können in denselben Proben?** (Anteil der Zufalls-Ergebnisse, die mindestens so gut sind)\n",
              *_tabelle(["", "Wert", *(ART.get(a, a.replace("zufallswahl", "zufällige Branchen")) for a in spalten)],
                        [[q["name"], z(wert if q["wert"] is None else q["wert"]), *(f"{z(100 * q['p'][a], 1)} %" for a in spalten)] for q in ohne]), ""]
    return t


def text(f, R=None, platz: int | None = None) -> str:
    e, pr, zu = (protokoll.lade(f.name, n) for n in ("suche", "pruefen", "zufall"))
    si = siegel.lies(f.name)
    t = [f"# {f.titel}\n", f.warum + "\n"]
    if e is None or pr is None:
        return "\n".join(t + [f"Erst rechnen: python -m sim.suche suche {f.name}, dann pruefen"])
    R = branchen.dazu(R or daten.reihen())
    x = pr["liste"][platz - 1] if platz else pr
    taktik, tor = aus_json(x["taktik" if platz else "gewaehlt"]), x if platz else pr["gates"]
    zz, ich, geteiltes = zeiten(f, R), regelname(taktik), geteilt.NAME in taktik
    lang = EURO if geteiltes else GANZ                         # der längste Zeitraum der Regel
    markt, mischung = ("Nasdaq halten", "Nasdaq und alle Branchen gleich halten") if geteiltes else ("Gesamtmarkt halten", "alle Branchen gleich halten")      # Maßstab der Gates
    t += [f"Gerechnete Varianten: {protokoll.zaehle(f.name)}. Zukunftsblick-Test: {e['zukunftsblick']}. {pr['zahl_bestanden']} von {len(pr['liste'])} bestehen alle Gates.",
          f"{f'Platz {platz} auf „Lernen“' if platz else 'Kandidat' if pr['bestanden'] else 'Beste Variante (Gates NICHT bestanden)'}: **{_name(taktik)}** ({kurz(taktik)})",
          f"Glatter Wert Lernen {z(x['glatt_lernen'])}, Lernen und Prüfen {z(x['glatt_gesamt'])}. Bester Wert auf „Lernen“ {z(e['wert_lernen']['bester'])}, Mitte aller Varianten "
          f"{z(e['wert_lernen']['median'])}, über 0: {e['wert_lernen']['positiv']}."]
    t += _proben(zu, x["glatt_gesamt"], ohne_koennen(taktik, R, zu) if zu else [])
    t.append("Gates 2013–2020: " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in tor["gates"].items()) + ".")
    # Vergleich
    v = {n: vergleichszeilen(taktik, q) for n, q in zz.items()}
    t += ["\n**Vergleich** (Ø Monat / größter Rücksetzer / Calmar)\n", *_tabelle(["", *zz], [[n, *(_k(v[q][n]) for q in zz)] for n in v[ECHT]]
          + [[f"{ich}, doppelte Kosten", *(_k(konto(taktik, q.regel, q.von, q.bis, 2)) for q in zz.values())],
             ["A auf dem Nasdaq, doppelte Kosten", *(_k(q.nasdaq and konto(A, q.nasdaq, q.von, q.bis, 2)) for q in zz.values())]])]
    ba = besser_als_a(taktik, zz)
    t.append(f"\n**Besser als A nach der Vorab-Regel: {'JA' if all(y[2] for y in ba.values()) else 'NEIN'}** (" + "; ".join(f"{n}: {z(y[0], 3)} gegen {z(y[1], 3)}, {'ja' if y[2] else 'nein'}" for n, y in ba.items()) + ")")
    if geteiltes:
        y = vorsprung_vor_a(taktik, zz)
        k, o = y["fassungen"]["mit Kosten"], y["fassungen"]["ohne Kosten"]
        zeile = lambda name, a, b: [name, z(a["wert"], 3), f"{z(100 * a['p'], 1)} %", f"{z(100 * b['p'], 1)} %"]
        t += [f"\n**Kommt der Abstand zu A von der Auswahl?** (nur zur Information) Calmar geteilt durch den von A, es zählt der schlechtere der zwei Zeiträume. Vergleich: {y['n']} Ziehungen mit zufällig gewählten Branchen\n",
              *_tabelle(["", "Calmar durch Calmar von A", "zufällige Branchen mindestens so gut, mit Kosten", "ohne Kosten"],
                        [zeile("gewählte Regel", {**k, "wert": k["echt"]}, o), *(zeile(r, x, o["ohne"][r]) for r, x in k["ohne"].items())]),
              f"\nMit zufällig gewählten Branchen: Mitte {z(k['mitte'], 3)}, besser als A in beiden Zeiträumen in {z(100 * k['ueber_a'], 0)} % der Ziehungen (ohne Kosten {z(100 * o['ueber_a'], 0)} %)."]
    # Abstürze und Jahrzehnte
    namen = [ich, *(["nur Branchen-Rotation"] if geteiltes else []), "A auf dem Nasdaq", "A auf dem US-Gesamtmarkt", "Gesamtmarkt halten", "alle Branchen gleich halten",
             *(["Nasdaq halten", "Kandidat D"] if geteiltes else [])]
    reihen = {n: v[EURO if n == "A auf dem Nasdaq" else lang][n] for n in namen}
    def stueck(k, von, bis):
        return "–" if daten.tag(von) <= k["_tage"][0] and von != branchen.WERTUNG_AB else vergleich.im_abschnitt(k, von, bis)
    t += ["\n**Große Abstürze** (Nachbau, Ergebnis / größter Rücksetzer im Zeitraum)\n",
          *_tabelle(["", *reihen], [[n, *("–" if (y := stueck(k, von, bis)) == "–" else f"{z(y[0], 1)} / {z(y[1], 1)} %" for k in reihen.values())] for n, von, bis in KRISEN if not geteiltes or von >= "1973"])]
    zeilen = []
    for n, von, bis in JAHRZEHNTE_K if geteiltes else JAHRZEHNTE:
        q = vergleichszeilen(taktik, replace(zz[lang], von=von, bis=bis, nasdaq=zz[EURO].nasdaq if von >= ("1973" if geteiltes else "1980") else None))
        zeilen.append([n, *("–" if q[k] is None else f"{z(q[k]['monat'])} / {z(q[k]['dd'], 1)} %" for k in namen)])
    t += ["\n**Jahrzehnte** (Nachbau, Ø Monat / größter Rücksetzer)\n", *_tabelle(["", *namen], zeilen)]
    y = auswahl_allein(taktik, zz[lang].regel, [*(JAHRZEHNTE_K if geteiltes else JAHRZEHNTE), ("ganze Zeit", zz[lang].von, zz[lang].bis)])
    t += [f"\n**Was bringt die Auswahl allein?** Jahresrendite ohne Kosten: die stärksten Branchen gegen zufällig gewählte, gleiche Tage, gleicher Einsatz{', Teil A unverändert' if geteiltes else ''} (250 Ziehungen)\n",
          *_tabelle(["", "stärkste", "zufällige, Mitte", "Unterschied", "besser als so viel % der Ziehungen"],
                    [[q["name"], f"{z(q['regel'], 1)} %", f"{z(q['los'], 1)} %", f"{z(q['regel'] - q['los'], 1)}", f"{z(q['besser_als'], 0)} %"] for q in y])]
    # Depot
    t.append("")
    if not geteiltes:
        for n in (ECHT, GANZ):
            y = bestand(taktik, zz[n].regel, zz[n].von, zz[n].bis)
            t.append(f"Depot {n}: im Mittel {z(y['investiert'], 0)} % investiert, in {z(y['leer'], 0)} % der Monate alles bar, {z(y['wechsel'], 1)} neue Branchen pro Jahr. Im Depot in % der Monate: "
                     + ", ".join(f"{b} {z(a, 0)}" for b, a in y["anteil"].items()) + ".")
    # Pflichtangaben
    q = zz[ECHT]
    m, a = vergleich.startmonate(q.regel, taktik, "2011-01", "2018-01", q.bis), vergleich.startmonate(q.nasdaq, A, "2011-01", "2018-01", q.bis)
    t.append(f"\nStartmonate 2011-01 bis 2018-01, Ende 2020: Calmar besser als {markt} in {m['gegen_halten']} von {m['zahl']}, auch besser als {mischung.removesuffix(' halten')} in {m['gate']} "
             f"(doppelte Kosten {m['gate_doppelte_kosten']}), besser als A in {sum(m['je_start'][i][0] > a['je_start'][i][0] for i in m['je_start'])}.")
    nb, c, c_a = tor["nachbarn"], max(pruefung._calmar(v[ECHT][n]) for n in (markt, mischung)), v[ECHT]["A auf dem Nasdaq"]["calmar"]
    t.append(f"Nachbarn 2013–2020: {sum(n['calmar'] > c for n in nb)} von {len(nb)} besser als Halten ({z(c)}), {sum(n['calmar'] > c_a for n in nb)} besser als A ({z(c_a)}): " + ", ".join(z(n["calmar"]) for n in nb) + ".")
    for n, (x_, k) in {ich: (taktik, q.regel), "A auf dem Nasdaq": (A, q.nasdaq)}.items():
        y = vergleich.handelszeit(gewichte(x_, k), k, q.von, q.bis, schwelle(x_))
        o = vergleich.auftraege(gewichte(x_, k), k, q.von, q.bis, schwelle(x_))
        t.append(f"Handelszeit 2013–2020, {n}: Eröffnung {_k(y['eroeffnung'])}, Schluss desselben Tages {_k(y['schluss'])}, einen Tag später {_k(y['tag_spaeter'])}. "
                 f"Aufträge pro Jahr: {z(o['je_jahr'], 0)} an {z(o['tage_je_jahr'], 0)} Tagen, {o['verkaeufe']} Verkäufe.")
    for n in (ECHT, EURO):
        for wer in ("A auf dem Nasdaq", *(["Kandidat D"] if geteiltes else [])):
            y = pruefung.vorsprung({"taktik": pruefung.monatsstaende(v[n][ich]), "a": pruefung.monatsstaende(v[n][wer])}, "a")
            t.append(f"Wie sicher ist der Abstand zu {'D' if wer == 'Kandidat D' else 'A'} ({n}, Monate neu gewürfelt)? Mehr Rendite in {z(100 * y['rendite'], 0)} %, kleinerer Rücksetzer in {z(100 * y['dd'], 0)} %, besserer Calmar in "
                     f"{z(100 * y['calmar'], 0)} % der Fälle.")
    for n in (ECHT, lang):
        t.append(f"Entscheidung am 1., 6., 11., 16. Handelstag des Monats ({n}): " + ", ".join(_k(y) for y in anderer_tag(taktik, zz[n]).values()) + ".")
        if not geteiltes:
            t.append(f"Ohne eine Branche ({n}): " + ", ".join(f"{b} {_k(y)}" for b, y in ohne_eine(taktik, zz[n]).items()) + ".")
    if not geteiltes:
        us = Korb(branchen.welt_etf(R, nur_us=True))
        t.append(f"Nur US-ETFs mal Dollarkurs, ohne Umschalten auf Xetra, 2013–2020: {_k(konto(taktik, us, q.von, q.bis))}. Dieselbe Regel 2013–2020 auf den French-Daten: "
                 f"{_k(konto(taktik, zz[GANZ].regel, q.von, q.bis))}. Mit den US-ETFs 2000–2012: {_k(konto(taktik, us, '2000-01-01', '2012-12-31'))}, French-Daten 2000–2012: "
                 f"{_k(konto(taktik, zz[GANZ].regel, '2000-01-01', '2012-12-31'))}.")
        t += ["\n**Passt die Zuordnung?** Monatsrenditen in Dollar, French-Branche gegen US-ETF bis 2020\n",
              *_tabelle(["Branche", "ab", "Gleichlauf", "French pro Jahr", "ETF pro Jahr"], [[y["name"], y["ab"], z(y["gleichlauf"]), f"{z(y['french'], 1)} %", f"{z(y['etf'], 1)} %"] for y in gleichlauf(R)])]
    else:
        t.append(f"Dieselbe Regel 2013–2020 im Nachbau (French-Daten und Nasdaq mal Dollarkurs): {_k(konto(taktik, zz[EURO].regel, q.von, q.bis))}, A dort: {_k(konto(A, zz[EURO].nasdaq, q.von, q.bis))}.")
    # die 20 besten und alle Varianten
    t += [f"\n**Die {len(pr['liste'])} besten auf „Lernen“ in den Gates 2013–2020**\n",
          *_tabelle(["Variante", "Wert Lernen", "Wert bis 2020", "2013–2020", "verfehlt"],
                    [[_name(y["taktik"]), z(y["glatt_lernen"]), z(y["glatt_gesamt"]), _k(y["ergebnis"]), ", ".join(k for k, ok in y["gates"].items() if not ok) or "nichts"] for y in pr["liste"]])]
    from sim.suche import eichung4                             # erst hier, eichung4 braucht selbst diese Datei
    y = protokoll.lade("alle", eichung4.DATEI[f.name])
    if y and y["faelle"]:
        t += [f"\n**Könnte eine gute Rotation bestehen?** Erfundene Rotationen mit Vorwissen über den nächsten Monat{', als Branchen-Teil neben A' if geteiltes else ''}, Zahl der bestandenen Fälle\n",
              eichung4.tabelle(y["faelle"])]
    if platz:
        return "\n".join(t)
    l = alle_varianten(f, zz)
    spalten = [n for n in zz if n != GANZ]
    a13, a72 = (ba[n][1] for n in (ECHT, EURO))
    t += [f"\n**Alle {len(l)} Varianten** (Ø Monat / größter Rücksetzer / Calmar)\n", *_tabelle(["Variante", *spalten], [[_name(y["taktik"]), *(f"{z(y[n][0])} % / {z(y[n][1], 1)} % / {z(y[n][2])}" for n in spalten)] for y in l]),
          f"\nCalmar besser als A: {sum(y[ECHT][2] > a13 for y in l)} in {ECHT}, {sum(y[EURO][2] > a72 for y in l)} in {EURO}, {sum(y[ECHT][2] > a13 and y[EURO][2] > a72 for y in l)} in beiden. "
          f"Rücksetzer höchstens 20 %: " + ", ".join(f"{sum(y[n][1] >= -20 for y in l)} in {n}" for n in spalten) + ".",
          f"\nSiegel: {'zu' if si is None else 'festgeschrieben ' + si['festgeschrieben'] + ', geöffnet ' + (si['geoeffnet'] or 'nein')}."]
    if si and si["ergebnis"]:
        t += _nach_dem_siegel(si["ergebnis"], ich)
    return "\n".join(t)


def _nach_dem_siegel(d: dict, ich: str) -> list[str]:
    g, h, a, m, o = d["gates"], d["handelszeit"], d["auswahl"], d["startmonate"], d["auftraege"]
    jahre = sorted(d["vergleich"][ich]["je_jahr"], key=int)
    y = pruefung.vorsprung({"taktik": d["verlaeufe"][ich], "a": d["verlaeufe"]["A auf dem Nasdaq"]}, "a")
    return [f"\n**Ab 2021 (bis {d['bis']}), einmal geöffnet**\n",
            "Gates: " + ", ".join(f"{GATE_NAMEN[k]} {'ja' if ok else 'NEIN'}" for k, ok in g["gates"].items()) + f". Zukunftsblick-Test: {d['zukunftsblick']}.\n",
            *_tabelle(["", "ab 2021", "doppelte Kosten", *jahre], [[n, _k(k), _k(g["doppelte_kosten"]) if n == ich else "", *(f"{z(k['je_jahr'][j], 1)} %" for j in jahre)] for n, k in d["vergleich"].items()]),
            f"\nNachbarn: " + ", ".join(z(n["calmar"]) for n in g["nachbarn"]) + f". Startmonate 2021-01 bis 2024-01: besser als Halten in {m[ich]['gegen_halten']} von {m[ich]['zahl']}, auch als die feste Mischung in "
            f"{m[ich]['gate']}, besser als A in {sum(m[ich]['je_start'][i][0] > m['A auf dem Nasdaq']['je_start'][i][0] for i in m[ich]['je_start'])}.",
            f"Handelszeit: Eröffnung {_k(h['eroeffnung'])}, Schluss desselben Tages {_k(h['schluss'])}, einen Tag später {_k(h['tag_spaeter'])}. Aufträge pro Jahr: {z(o['je_jahr'], 0)} an {z(o['tage_je_jahr'], 0)} Tagen.",
            "Entscheidung am 1., 6., 11., 16. Handelstag des Monats: " + ", ".join(_k(k) for k in d["anderer_tag"].values()) + ".",
            f"Auswahl allein, ohne Kosten: stärkste Branchen {z(a['regel'], 1)} % pro Jahr, zufällig gewählte {z(a['los'], 1)} % (Mitte), besser als {z(a['besser_als'], 0)} % der Ziehungen.",
            "Ohne eine Branche: " + ", ".join(f"{b} {_k(k)}" for b, k in d["ohne_eine"].items()) + ".",
            f"Im Depot in % der {len(d['depot'])} Monate: " + ", ".join(f"{b} {z(100 * sum(b in x for x in d['depot'].values()) / len(d['depot']), 0)}" for b in BRANCHEN)
            + f", alles bar {z(100 * sum(not x for x in d['depot'].values()) / len(d['depot']), 0)}.",
            *(f"Tiefste Rücksetzer, {n}: " + ", ".join(f"{z(x['dd'], 1)} % ({x['hoch']} bis {x['tief']}, {'wieder oben ' + x['wieder'] if x['wieder'] else 'noch nicht wieder oben'})" for x in d["tiefste"][n]) + "."
              for n in (ich, "A auf dem Nasdaq")),
            f"Abstand zu A (Monate neu gewürfelt): mehr Rendite in {z(100 * y['rendite'], 0)} %, kleinerer Rücksetzer in {z(100 * y['dd'], 0)} %, besserer Calmar in {z(100 * y['calmar'], 0)} % der Fälle."]
