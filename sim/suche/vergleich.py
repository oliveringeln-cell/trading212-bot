"""Vergleiche für den Bericht der zweiten Runde (gemeinsam/wissen/taktik-suche-2.md).

  python -m sim.suche.vergleich        alle Tabellen als Markdown, nur Kurse bis 2020

Stellt die beste Variante von D („Geteiltes Konto“) und E („Trend je Anlage“) neben Kandidat A, H1, Nasdaq halten und „halb
Nasdaq, halb US-Anleihen“: voller und halber Einsatz, Aufträge pro Jahr, wann welcher Teil fiel, kleines Konto, Abstand zum
Ziel. Rein beschreibend: Auswahl, Gates und Zufallsvergleich stehen fest, bevor hier etwas gerechnet wird.
"""
from __future__ import annotations

import sys

import numpy as np

from sim.suche import daten, protokoll, pruefung, rechner
from sim.suche.bausteine import KANDIDAT_A, aus_json, entscheidungstage, fortschreiben, gewichte, kurz, nutzt, rotation_teil, schwelle
from sim.suche.bericht import z
from sim.suche.welten import Korb, Welt, anleger_de, handelswelt

A = {**KANDIDAT_A, "schwelle": {"punkte": 10}}
GANZ = "1972–2020, Nachbau"
ECHT = "2013–2020, echte ETFs"
ABSCHNITTE = [("1973/74", "1973-01-01", "1974-12-31"), ("1985–1988", "1985-01-01", "1988-12-31"), ("2000–März 2003", "2000-03-01", "2003-03-31"),
              ("Okt. 2007–März 2009", "2007-10-01", "2009-03-31"), ("Feb.–April 2020", "2020-02-01", "2020-04-30")]
JAHRZEHNTE = [("1973–1981", "1973-01-01", "1981-12-31"), ("1982–1989", "1982-01-01", "1989-12-31"), ("1990–1999", "1990-01-01", "1999-12-31"),
              ("2000–2009", "2000-01-01", "2009-12-31"), ("2010–2020", "2010-01-01", "2020-12-31")]
# Kurs je Anteil in Euro, 2026, grob gerundet, aus öffentlichen Seiten. Nur für die Frage, wie viel eine Rundung ausmacht.
PREIS = {"nasdaq": 1450.0, "sp500": 740.0, "dax": 210.0, "gold": 115.0, "anleihen": 147.0, "geldmarkt": 151.0}
# Nachkommastellen je Order bei Trading 212: geprüft für SXRV (5) und SXR8 (4), sonst vorsichtig 2 angenommen
STELLEN = {"nasdaq": 5, "sp500": 4, "dax": 2, "gold": 2, "anleihen": 2, "geldmarkt": 2}


def teilnehmer(korb: Korb, taktiken: dict) -> dict:
    """Name -> (Zielgewichte, Handelsschwelle). taktiken: Name -> Taktik für D und E."""
    n, b = korb.rolle("nasdaq"), korb.rolle("anleihen")
    t = {name: (gewichte(x, korb), schwelle(x)) for name, x in taktiken.items()}
    t["Kandidat A"] = gewichte(A, korb), schwelle(A)
    t["H1"] = pruefung.h1_gewichte(korb), pruefung.H1_SCHWELLE
    t["Nasdaq halten"] = pruefung.fest(korb, [n]), 0.0
    t["halb Nasdaq, halb US-Anleihen"] = pruefung.fest(korb, [n, b]), 0.0
    t["feste Mischung aller fünf"] = pruefung.fest(korb, [int(k) for k in np.flatnonzero(korb.risiko)]), 0.0
    return t


def zeitraeume(R: dict) -> dict:
    """Name -> (Korb, von, bis). Der Nachbau beginnt, sobald der längste Durchschnitt Kurse genug hat (April 1972)."""
    de = Korb(anleger_de(R))
    return {ECHT: (Korb(handelswelt(R)), *pruefung.PRUEFEN), GANZ: (de, daten.datum(de.welt.tage[de.welt.start]), "2020-12-31")}


def auftraege(W, korb: Korb, von, bis, h: float, einsatz: float = 1.0, kosten: float = rechner.KOSTEN) -> dict:
    """Wie oft wird gehandelt? Käufe und Verkäufe je ETF zählen einzeln, gerechnet mit der langsamen Schleife."""
    w = korb.welt
    s = rechner.zeitraum(w.tage, von, bis)
    X = pruefung._erste_zeile(W[:s.stop], s.start) * einsatz
    r = rechner.einfach(w.on[s], w.idt[s], X, h * einsatz, kosten)
    jahre = (w.tage[s.stop - 1] - w.tage[s.start]) / 365.25
    a = [x for x in r["auftraege"] if abs(x[2]) > 1e-9]                         # Rundungsreste des Rechners sind keine Aufträge
    return dict(je_jahr=len(a) / jahre, tage_je_jahr=len({x[0] for x in a}) / jahre, zahl=len(a), verkaeufe=sum(x[2] < 0 for x in a), konto=r["konto"])


def tief(k: dict) -> dict:
    """Der größte Rücksetzer eines Kontos: wann war das Hoch, wann das Tief, wann war er aufgeholt."""
    e, t = np.concatenate([[1.0], k["_konto"]]), np.concatenate([k["_tage"][:1], k["_tage"]])
    dd = e / np.maximum.accumulate(e) - 1
    b = int(dd.argmin())
    a = int(e[:b + 1].argmax())
    c = np.flatnonzero(e[b:] >= e[a])
    return dict(dd=100 * float(dd[b]), hoch=str(daten.datum(t[a]).date()), tief=str(daten.datum(t[b]).date()), wieder=str(daten.datum(t[b + c[0]]).date()) if len(c) else None)


def im_abschnitt(k: dict, von, bis) -> tuple:
    """Ergebnis und größter Rücksetzer in einem Zeitfenster, aus dem durchlaufenden Konto."""
    s = rechner.zeitraum(k["_tage"], von, bis)
    x = k["_konto"][s.start - 1:s.stop]
    return 100 * float(x[-1] / x[0] - 1), 100 * float((x / np.maximum.accumulate(x) - 1).min())


# ---------------------------------------------------------------------------
def kleines_konto(korb: Korb, W, h: float, start: float, stellen: dict | None = STELLEN, minimum: float = 1.0, ab_betrag: float = 0.0, einsatz: float = 1.0,
                  jahre=range(2013, 2021), preis: dict = PREIS, kosten: float = rechner.KOSTEN) -> dict:
    """Echte Stückzahlen statt Prozente. Jedes Jahr beginnt neu mit `start` Euro Bargeld, damit das Konto klein bleibt, und jeder
    Anteil kostet am Jahresanfang so viel wie heute (PREIS).
    stellen     erlaubte Nachkommastellen je ETF (0 = nur ganze Anteile, None = ohne Rundung), gerundet wird immer nach unten
    minimum     kleinster Betrag je Order (Trading 212: 1 Euro)
    ab_betrag   Ziele unter diesem Betrag werden gar nicht erst gekauft
    """
    w, c2 = korb.welt, kosten / 200
    rund = [None if stellen is None else 10.0 ** stellen[r] for r in w.rollen]
    f_ges, dd_max, orders, unter, zwei, entfallen, n_tage, gehalten = 1.0, 0.0, 0, 0, 0, 0, 0, 0
    for j in jahre:
        s = rechner.zeitraum(w.tage, f"{j}-01-01", f"{j}-12-31")
        X = pruefung._erste_zeile(W[:s.stop], s.start) * einsatz
        schluss = w.wert[s] / w.wert[s.start - 1] * [preis[r] for r in w.rollen]
        handel = schluss / w.idt[s]
        bar, n, hoch, e = start, np.zeros(w.K), start, start
        for t in range(len(X)):
            p = handel[t]
            G = bar + float(n @ p)
            kauf = {}
            for k in range(w.K):
                if np.isnan(X[t, k]):
                    continue
                soll = X[t, k] * G
                if soll < ab_betrag:
                    soll = 0.0
                d = soll - n[k] * p[k]
                if soll == 0 and n[k] > 0:
                    q = n[k]                                                # alles verkaufen, auch Reste
                elif abs(d) <= h * einsatz * G or d == 0:
                    continue
                elif d > 0:
                    kauf[k] = d
                    continue
                else:
                    q = -d / p[k] if rund[k] is None else np.floor(-d / p[k] * rund[k]) / rund[k]
                    if q * p[k] < minimum or q == 0:
                        entfallen += 1
                        continue
                n[k] -= q
                bar += q * p[k] * (1 - c2)
                orders += 1
            bedarf = sum(kauf.values()) * (1 + c2)
            f = min(1.0, bar / bedarf) if bedarf > 0 else 1.0
            for k, d in kauf.items():
                q = d * f / p[k] if rund[k] is None else np.floor(d * f / p[k] * rund[k] + 1e-9) / rund[k]
                if q * p[k] < minimum or q == 0:
                    entfallen += 1
                    continue
                n[k] += q
                bar -= q * p[k] * (1 + c2)
                orders += 1
            wert = n * schluss[t]
            e = bar + float(wert.sum())
            hoch = max(hoch, e)
            dd_max = min(dd_max, e / hoch - 1)
            klein = int(((wert > 0) & (wert < 50)).sum())
            unter, zwei, n_tage, gehalten = unter + (klein >= 1), zwei + (klein >= 2), n_tage + 1, gehalten + int((wert > 0).sum())
        f_ges *= e / start
    J = len(jahre)
    return dict(monat=100 * (f_ges ** (1 / (12 * J)) - 1), dd=100 * dd_max, orders_jahr=orders / J, unter_50=unter / n_tage, zwei_unter_50=zwei / n_tage,
                entfallen=entfallen, etfs=gehalten / n_tage)


# ---------------------------------------------------------------------------
# Pflichtangaben aus suchregeln.md („Dazu immer in den Bericht“)
def zum_schluss(korb: Korb) -> Korb:
    """Dieselbe Welt, gehandelt wird aber erst zum Schluss desselben Tages statt zur Eröffnung."""
    w = korb.welt
    return Korb(Welt(w.name, w.gruppe, w.tage, w.rollen, w.klassen, w.on * w.idt, np.ones_like(w.idt), w.wert, w.sig, w.start), ohne=korb.ohne)


def handelszeit(W, korb: Korb, von, bis, h: float) -> dict:
    """Was kostet Unpünktlichkeit? Eröffnung (die Regel), Schluss desselben Tages, Eröffnung einen Tag später."""
    return dict(eroeffnung=pruefung.konto(W, korb, von, bis, h), schluss=pruefung.konto(W, zum_schluss(korb), von, bis, h),
                tag_spaeter=pruefung.konto(np.concatenate([W[:1], W[:-1]]), korb, von, bis, h))


def startmonate(korb: Korb, taktik: dict, erster: str, letzter: str, bis, kosten: float = rechner.KOSTEN) -> dict:
    """Hängt das Calmar-Gate am Startmonat? Jeder Monat ist einmal der Anfang, das Ende bleibt gleich. Verglichen wird wie im
    Gate: Nasdaq halten und, bei mehreren Anlagen, zusätzlich die feste Mischung der benutzten Anlagen."""
    W, h, ks = gewichte(taktik, korb), schwelle(taktik), nutzt(taktik, korb)
    rechnungen = [(W, h, kosten), (W, h, 2 * kosten), (pruefung.fest(korb, [korb.kern]), 0.0, kosten)] + ([(pruefung.fest(korb, ks), 0.0, kosten)] if len(ks) > 1 else [])
    je = {}
    for m in np.arange(np.datetime64(erster, "M"), np.datetime64(letzter, "M") + np.timedelta64(1, "M")):
        s = rechner.zeitraum(korb.welt.tage, f"{m}-01", bis)
        if s.stop - s.start >= 250:                                                 # unter einem Jahr sagt ein Calmar nichts
            je[str(m)] = [float(pruefung._calmar(pruefung.konto(X, korb, f"{m}-01", bis, a, b))) for X, a, b in rechnungen]
    x = np.array(list(je.values())).reshape(len(je), len(rechnungen))
    return dict(zahl=len(x), gegen_halten=int((x[:, 0] > x[:, 2]).sum()), gate=int((x[:, 0] > x[:, 2:].max(1)).sum()), gate_doppelte_kosten=int((x[:, 1] > x[:, 2:].max(1)).sum()),
                je_start=je)


def nachbarn_ueber_halten(f, taktik: dict, korb: Korb, von, bis) -> dict:
    """Wie viele direkte Nachbarn schlagen selbst den Nasdaq und die feste Mischung?"""
    g = pruefung.gates(f, taktik, korb, von, bis)
    ziel = max(pruefung._calmar(x) for x in g["massstab"].values())
    return dict(zahl=len(g["nachbarn"]), besser=sum(n["calmar"] > ziel for n in g["nachbarn"]), ziel=ziel, liste=g["nachbarn"])


def fenster(R: dict, taktik: dict, von, bis) -> dict:
    """D neben allen Vergleichen in einem Zeitraum mit echten ETFs. Läuft auch einmal beim Öffnen des Siegels von D mit. Die
    Rotation allein fehlt hier mit Absicht: Sie gehört zu Familie B, und deren Siegel bleibt zu."""
    k, out = Korb(handelswelt(R)), {}
    for name, (W, h) in teilnehmer(k, {"D Geteiltes Konto": taktik}).items():
        x = handelszeit(W, k, von, bis, h)
        voll, halb = x["eroeffnung"], pruefung.konto(W, k, von, bis, h, einsatz=0.5)
        out[name] = dict(voll=pruefung.ohne_verlauf(voll), halb=pruefung.ohne_verlauf(halb), zum_schluss=pruefung.ohne_verlauf(x["schluss"]),
                         einen_tag_spaeter=pruefung.ohne_verlauf(x["tag_spaeter"]), tief=tief(voll), verlauf=pruefung.monatsstaende(voll),
                         auftraege={a: b for a, b in auftraege(W, k, von, bis, h).items() if a != "konto"})
    return out


def gegen_a(R: dict, taktik: dict) -> dict:
    """Wie sicher ist der Vorsprung vor Kandidat A? Monate in 3er-Stücken neu gewürfelt, Anteil der Fälle, in denen die Taktik vorn liegt."""
    out = {}
    for name, (k, von, bis) in zeitraeume(R).items():
        x = {n: pruefung.monatsstaende(pruefung.konto(gewichte(t, k), k, von, bis, schwelle(t))) for n, t in (("taktik", taktik), ("a", A))}
        out[name] = pruefung.vorsprung(x, "a")
    return out


def anderer_tag(R: dict, taktik: dict, verschoben=(0, 5, 10, 15), zeiten: dict | None = None) -> dict:
    """Hängt D daran, dass die Rotation genau am ersten Handelstag des Monats entscheidet? Nur zur Einordnung, keine Auswahl."""
    a, r = taktik["geteilt"]["anteil"] / 100, {b: x for b, x in rotation_teil(taktik["geteilt"]).items() if b != "takt"}
    out = {}
    for name, (k, von, bis) in (zeiten or zeitraeume(R)).items():
        taeglich, erster = gewichte(r, k), np.flatnonzero(entscheidungstage(k.welt, "monat"))
        for n in verschoben:
            X = np.full_like(taeglich, np.nan)
            X[0] = 0.0
            i = erster[erster + n < len(X)] + n
            X[i] = taeglich[i]
            out[name, n] = pruefung.konto(a * gewichte(KANDIDAT_A, k) + (1 - a) * fortschreiben(X), k, von, bis, schwelle(taktik))
    return out


def abstand_zum_ziel(R: dict, taktiken: list[dict], ziel: float = 1.0) -> dict:
    """Alle Varianten in beiden Zeiträumen: Wie viele schaffen 1 % pro Monat bei höchstens 10, 15 oder 20 % Rücksetzer?"""
    out = {}
    for name, (k, von, bis) in zeitraeume(R).items():
        x = [pruefung.konto(gewichte(t, k), k, von, bis, schwelle(t)) for t in taktiken]
        out[name] = {g: dict(treffer=sum(y["monat"] >= ziel and y["dd"] >= -g for y in x), zahl=len(x),
                             bester=max((y["monat"] for y in x if y["dd"] >= -g), default=None)) for g in (10, 15, 20)}
    return out


# ---------------------------------------------------------------------------
def pflichtangaben(R: dict, D: dict, E: dict) -> list[str]:
    """Startmonate, Nachbarn und Handelszeit für D, E und zum Vergleich A. Dazu 2013–2019, also ohne den Corona-Absturz."""
    from sim.suche import suche
    k, von, bis = zeitraeume(R)[ECHT]
    drei = {"D": (D, "geteiltes_konto"), "E": (E, "trend_je_anlage"), "A": (A, "trend_schwankung")}
    t = [f"\n**Handelszeit, {ECHT}** (Ø Monat / größter Rücksetzer / Calmar)\n", "| | Eröffnung (Regel) | Schluss desselben Tages | Eröffnung einen Tag später |", "|---|---|---|---|"]
    for n, (x, _) in drei.items():
        t.append(f"| {n} | " + " | ".join(f"{z(y['monat'])} % / {z(y['dd'], 1)} % / {z(y['calmar'])}" for y in handelszeit(gewichte(x, k), k, von, bis, schwelle(x)).values()) + " |")
    t += ["\n**Startmonate, Januar 2011 bis Januar 2018, Ende immer Dezember 2020**\n", "| | Startmonate | Calmar besser als Nasdaq halten | Gate hält (auch gegen die feste Mischung) | auch bei doppelten Kosten |", "|---|---|---|---|---|"]
    s = {n: startmonate(k, x, "2011-01", "2018-01", bis) for n, (x, _) in drei.items()}
    for n, y in s.items():
        t.append(f"| {n} | {y['zahl']} | {y['gegen_halten']} | {y['gate']} | {y['gate_doppelte_kosten']} |")
    t += ["\nCalmar bei Start im Januar, D / Nasdaq halten / feste Mischung: " + ", ".join(f"{j}: {z(x[0])} / {z(x[2])} / {z(x[3])}" for j in range(2011, 2019) for x in [s["D"]["je_start"][f"{j}-01"]]) + "."]
    t += ["Nachbarn, die selbst Nasdaq halten und die feste Mischung schlagen: " + "; ".join(
        "{} {} von {} ({})".format(n, y["besser"], y["zahl"], ", ".join(z(v["calmar"]) for v in y["liste"])) for n, (x, f) in drei.items()
        for y in [nachbarn_ueber_halten(suche.lade_familie(f), x, k, von, bis)]) + "."]
    x = fenster(R, D, von, "2019-12-31")
    t += ["Nur bis Ende 2019 (ohne Corona-Absturz): " + "; ".join(f"{n} {z(y['voll']['monat'])} % / {z(y['voll']['dd'], 1)} % / {z(y['voll']['calmar'])}" for n, y in x.items()) + "."]
    return t


def text(R: dict, D: dict, E: dict) -> str:
    """Alle Tabellen als Markdown. D und E: die gewählten Varianten."""
    t = [f"D: {kurz(D)}", f"E: {kurz(E)}"]
    rot = {**rotation_teil(D["geteilt"]), "schwelle": D["schwelle"]}
    for name, (k, von, bis) in zeitraeume(R).items():
        T = teilnehmer(k, {"D Geteiltes Konto": D, "E Trend je Anlage": E})
        T["nur die Rotation aus D"] = gewichte(rot, k), schwelle(rot)
        t += [f"\n**{name}** (Ø Monat / größter Rücksetzer / Calmar)\n", "| | voller Einsatz | halber Einsatz | Aufträge pro Jahr (an Tagen) | größter Rücksetzer von, bis, aufgeholt |", "|---|---|---|---|---|"]
        for n, (W, h) in T.items():
            voll, halb = (pruefung.konto(W, k, von, bis, h, einsatz=x) for x in (1.0, 0.5))
            a, q = auftraege(W, k, von, bis, h), tief(voll)
            if abs(a["konto"][-1] / voll["_konto"][-1] - 1) > 1e-9:
                raise AssertionError(f"{n}: schnelle und langsame Rechnung verschieden")
            t.append(f"| {n} | " + " | ".join(f"{z(x['monat'])} % / {z(x['dd'], 1)} % / {z(x['calmar'])}" for x in (voll, halb))
                     + f" | {z(a['je_jahr'], 0)} ({z(a['tage_je_jahr'], 0)}) | {q['hoch']}, {q['tief']}, {q['wieder'] or 'nie'} |")
    k, von, bis = zeitraeume(R)[GANZ]
    T = {"nur A": (gewichte(A, k), schwelle(A)), "nur die Rotation": (gewichte(rot, k), schwelle(rot)), "D zusammen": (gewichte(D, k), schwelle(D))}
    K = {n: pruefung.konto(W, k, von, bis, h) for n, (W, h) in T.items()}
    t += ["\n**Fallen die beiden Teile wirklich zu verschiedenen Zeiten?** (Nachbau, Ergebnis / größter Rücksetzer)\n", "| | " + " | ".join(K) + " |", "|---|" + "---|" * len(K)]
    for a, v, b in ABSCHNITTE:
        t.append(f"| {a} | " + " | ".join("{} / {} %".format(*(z(y, 1) for y in im_abschnitt(x, v, b))) for x in K.values()) + " |")
    T = teilnehmer(k, {"D": D, "E": E})
    t += ["\n**Jahrzehnte** (Nachbau in Euro, Ø Monat / größter Rücksetzer)\n", "| | " + " | ".join(T) + " |", "|---|" + "---|" * len(T)]
    for a, v, b in JAHRZEHNTE:
        t.append(f"| {a} | " + " | ".join(f"{z(x['monat'])} / {z(x['dd'], 1)} %" for x in (pruefung.konto(W, k, v, b, h) for W, h in T.values())) + " |")
    t.append("\n**D gegen A:** " + "; ".join(f"{n}: mehr Rendite in {z(100 * x['rendite'], 0)} %, kleinerer Rücksetzer in {z(100 * x['dd'], 0)} %, besserer Calmar in "
                                             f"{z(100 * x['calmar'], 0)} % der Fälle" for n, x in gegen_a(R, D).items()) + ".")
    t += ["\n**D, wenn die Rotation an einem anderen Tag im Monat entscheidet** (Ø Monat / größter Rücksetzer / Calmar)\n", f"| Handelstag im Monat | {ECHT} | {GANZ} |", "|---|---|---|"]
    x = anderer_tag(R, D)
    for n in dict.fromkeys(n for _, n in x):
        t.append(f"| {n + 1}. | " + " | ".join(f"{z(x[a, n]['monat'])} % / {z(x[a, n]['dd'], 1)} % / {z(x[a, n]['calmar'])}" for a in (ECHT, GANZ)) + " |")
    t += pflichtangaben(R, D, E)
    k = zeitraeume(R)[ECHT][0]
    t += ["\n**Kleines Konto, 2013–2020, jedes Jahr neu mit diesem Betrag** (Ø Monat / größter Rücksetzer im Jahr)\n",
          "| Taktik | Konto | gerechnet | mit Bruchteilen, ab 1 € | nichts unter 50 € kaufen | nur ganze Anteile | Tage mit einer Position unter 50 € | mit zwei oder mehr |", "|---|---|---|---|---|---|---|---|"]
    ganz = dict.fromkeys(STELLEN, 0)
    for name, x in (("D", D), ("E", E), ("A", A)):
        W, h = gewichte(x, k), schwelle(x)
        for einsatz in (1.0, 0.5):
            ideal = kleines_konto(k, W, h, 1000.0, None, 0.0, einsatz=einsatz)
            for start in (250.0, 500.0, 1000.0, 2000.0, 5000.0):
                b, f, g = (kleines_konto(k, W, h, start, s, ab_betrag=m, einsatz=einsatz) for s, m in ((STELLEN, 0.0), (STELLEN, 50.0), (ganz, 0.0)))
                t.append(f"| {name}{'' if einsatz == 1 else ', halber Einsatz'} | {z(start, 0)} € | " + " | ".join(f"{z(y['monat'])} / {z(y['dd'], 1)} %" for y in (ideal, b, f, g))
                         + f" | {z(100 * b['unter_50'], 0)} % | {z(100 * b['zwei_unter_50'], 0)} % |")
    from sim.suche import mutation, suche
    for name in ("geteiltes_konto", "trend_je_anlage"):
        f = suche.lade_familie(name)
        x = abstand_zum_ziel(R, mutation.raster(f.raeume[0]))
        t += [f"\n**Abstand zum Ziel, alle {x[ECHT][20]['zahl']} Varianten von „{f.titel}“**\n", "| Rücksetzer höchstens | " + " | ".join(x) + " |", "|---|---|---|"]
        for g in (10, 15, 20):
            t.append(f"| {g} % | " + " | ".join("keine" if y[g]["bester"] is None else f"{y[g]['treffer']} mit 1 % pro Monat, beste bringt {z(y[g]['bester'])} %" for y in x.values()) + " |")
    return "\n".join(t)


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    print(text(daten.reihen(), *(aus_json(protokoll.lade(n, "pruefen")["gewaehlt"]) for n in ("geteiltes_konto", "trend_je_anlage"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
