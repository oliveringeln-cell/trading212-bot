"""Suche 6: Trendfonds neben Kandidat A (Bericht: gemeinsam/wissen/taktik-suche-6.md).

  python -m sim.suche.trendfonds         Daten holen (einmal, nur bis Ende 2020), Güte und Abschlag zeigen
  python -m sim.suche.runde6 eichen      findet die Probe einen guten Fonds? Nur erfundene Fonds, darf vor der Anmeldung laufen
  python -m sim.suche.runde6 rechnen     Varianten, Alternativen, Kandidat D, Gates, Pflichtangaben (erst nach der Anmeldung)
  python -m sim.suche.runde6 probe       Zufallsprobe mit 4- und 12-Wochen-Stücken, dazu der Fonds zur falschen Zeit
  python -m sim.suche.runde6 text        alle Tabellen des Berichts als Markdown (runde6_text.py)
  python -m sim.suche.runde6 alles       die vier Schritte nacheinander, rund 15 Minuten

Die Probe: Der Fonds verliert sein Können (Mehrertrag über den Geldmarkt im Mittel null, in Stücken neu gewürfelt), A bleibt echt. Gerechnet werden
wieder alle zehn Varianten in beiden Zeiträumen. Probenwert ist der Vorsprung vor A mit halbem Einsatz bei gleichem größten Rücksetzer, gemittelt über
beide Zeiträume. Eine Variante zählt nur, wenn sie in BEIDEN vor A liegt, und es gilt die beste. Bestanden: höchstens 5 % der Fonds ohne Können sind
mindestens so gut wie der echte, bei beiden Stücklängen.
"""
from __future__ import annotations

import csv
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from sim.suche import daten, protokoll, pruefung, rechner, trendfonds
from sim.suche.bausteine import gewichte, schwelle
from sim.suche.standbein import (AUFTEILUNGEN, KOSTEN_A, KOSTEN_ETF, KOSTEN_FONDS, LERNEN, NUR_A, PRUEFEN, SCHWELLE_ZWEI, WAEHRUNG, Aufteilung, Strecke, einfach, fonds_mehr, fonds_wege,
                                 gleicher_ruecksetzer, massstab, rechne, strecke, strecken, vorsprung, wuerfeln)
from sim.suche.welten import Korb, anleger_de, handelswelt

FAMILIE = "trendfonds_neben_a"
IM_PROTOKOLL = "Zweites Standbein (Trendfonds)"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
VARIANTEN = [(a, w) for w in range(len(WAEHRUNG)) for a in AUFTEILUNGEN]
AUF, SPALTE = [a for a, _ in VARIANTEN], [w for _, w in VARIANTEN]
NAMEN = [f"{a.name}, {WAEHRUNG[w]}" for a, w in VARIANTEN]
STUECKE = {"4 Wochen": {"lernen": 1, "pruefen": 20}, "12 Wochen": {"lernen": 3, "pruefen": 60}}      # Monate bzw. Handelstage
GRENZE, SAAT, STAPEL = 0.05, 6, 250          # Stapel klein lassen: Ab 32.768 Konten auf einmal überschriebe altes numpy unter Python 3.14 Zwischenwerte (fallen.md)
ZUEGE = 2000
KOSTEN = (KOSTEN_A, KOSTEN_FONDS)
STUFEN = (0, 1, 2, 3, 4, 5, 6, 8, 10)
ANDERE = {"geldmarkt": "Geldmarkt (XEON)", "gold": "Gold (4GLD)", "anleihen": "US-Anleihen (IUSM)"}
KANDIDAT_D = {"geteilt": {"anteil": 70, "monate": (6,), "anzahl": 2}, "schwelle": {"punkte": 5}}       # gewählt in Suche 2, unverändert
A_VOLL, IMMER = Aufteilung("A voll", 1.0), Aufteilung("Nasdaq mit festem Anteil", 1.0)
JAHRZEHNTE = [("1985–1989", "1985-01-01", "1989-12-31"), ("1990–1999", "1990-01-01", "1999-12-31"), ("2000–2009", "2000-01-01", "2009-12-31"),
              ("2010–2020", "2010-01-01", "2020-12-31"), ("magere Zeit 2011–2019", "2011-01-01", "2019-12-31"), ("1985–2020 am Stück", LERNEN[0], PRUEFEN[1])]
KRISEN = [("März 2000–März 2003", "2000-03-01", "2003-03-31"), ("Okt. 2007–März 2009", "2007-10-01", "2009-03-31"), ("Feb.–April 2020", "2020-02-01", "2020-04-30")]


# ---------------------------------------------------------------------------
# Kennzahlen und Gates, für viele Fonds auf einmal
def calmar(monat, dd):
    return 100 * ((1 + np.asarray(monat) / 100) ** 12 - 1) / np.maximum(-np.asarray(dd), 1e-9)


def nachbarn(a: Aufteilung) -> list[tuple[Aufteilung, float]]:
    """Ein Schritt höher und tiefer: Anteil der zweiten Anlage um 10 Punkte (auffüllen: Quote um 25 Punkte), Schwelle halb und doppelt."""
    if a.quote:
        teile = [Aufteilung(f"A voll, {100 * q:.0f} % vom freien Geld", 1.0, quote=q) for q in (a.quote - 0.25, a.quote + 0.25) if q <= 1]
    elif a.einsatz + a.fest >= 1 - 1e-9:
        teile = [Aufteilung(f"A {100 * (a.einsatz - x):.0f} % + {100 * (a.fest + x):.0f} %", a.einsatz - x, fest=a.fest + x) for x in (0.10, -0.10)]
    else:
        teile = [Aufteilung(f"A {100 * a.einsatz:.0f} % + {100 * (a.fest + x):.0f} %", a.einsatz, fest=a.fest + x) for x in (-0.10, 0.10)]
    return [(t, SCHWELLE_ZWEI) for t in teile] + [(a, 0.025), (a, 0.10)]


def mischung(st: Strecke, on2: np.ndarray, kosten=KOSTEN, lam=1.0) -> dict:
    """Ganz ohne Taktik: halb Nasdaq, halb Fonds, am ersten Handelstag des Jahres wieder angeglichen. on2: (T, N), lam: Größe des Ganzen, Rest bar."""
    jahr = daten.kalender(st.tage).year.to_numpy()
    H, Z, bar, hoch, dd = np.zeros(on2.shape[1]), np.zeros(on2.shape[1]), np.ones(on2.shape[1]), 1.0, 0.0
    c1, c2 = kosten[0] / 200, kosten[1] / 200
    for t in range(st.T):
        H, Z = H * st.on[t], Z * on2[t]
        if t == 0 or jahr[t] != jahr[t - 1]:
            G = bar + H + Z
            G = G - np.abs(lam * G / 2 - H) * c1 - np.abs(lam * G / 2 - Z) * c2
            H, Z, bar = lam * G / 2, lam * G / 2, (1 - lam) * G
        H = H * st.idt[t]
        if st.ablesen[t]:
            E = bar + H + Z
            hoch = np.maximum(hoch, E)
            dd = np.minimum(dd, E / hoch - 1)
    return dict(monat=100 * ((bar + H + Z) ** (1 / (12 * st.jahre)) - 1), dd=100 * dd)


def mischung_gleich(st: Strecke, on2: np.ndarray, ziel: float, kosten=KOSTEN) -> dict:
    """Die feste Mischung, so groß gestellt, dass ihr größter Rücksetzer `ziel` erreicht (höchstens alles investiert)."""
    a, b = np.zeros(on2.shape[1]), np.ones(on2.shape[1])
    a = np.where(mischung(st, on2, kosten)["dd"] >= ziel, 1.0, a)
    for _ in range(14):
        m = (a + b) / 2
        gut = mischung(st, on2, kosten, m)["dd"] >= ziel
        a, b = np.where(gut, m, a), np.where(gut, b, m)
    return dict(mischung(st, on2, kosten, a), lam=a)


def halten(st: Strecke) -> dict:
    x = rechne(st, [Aufteilung("Nasdaq halten", 1.0)], soll=np.ones(st.T), kosten=(KOSTEN_A, 0.0))
    return dict(monat=float(x["monat"][0, 0]), dd=float(x["dd"][0, 0]))


def gates(st: Strecke, auf: list[Aufteilung], spalte, on2, kosten=KOSTEN) -> dict:
    """Die sechs Gates aus suchregeln.md für jede Aufteilung und jeden Fonds, alle Felder (N, V). Gerechnet mit der Größe, die im Namen steht.

    „mischung“ und „mischung2“ (doppelte Kosten) sagen, ob die Taktik auch „halb Nasdaq, halb Fonds“ schlägt. In Suche 1 und 2 war das Teil der Gates.
    Hier zählt es nur zur Information: Die Mischung enthält denselben Fonds. Je besser der Fonds, desto höher läge die Latte, und gerade gute fielen durch
    (mit erfundenen Fonds geprüft, siehe taktik-suche-6.md)."""
    spalte, jahr = np.asarray(spalte), daten.kalender(st.tage).year.to_numpy()
    ende = np.flatnonzero(np.concatenate([jahr[1:] != jahr[:-1], [True]]))
    t = rechne(st, auf, on2, None, spalte, kosten=kosten, stand_an=ende)
    t2 = rechne(st, auf, on2, None, spalte, kosten=(2 * kosten[0], 2 * kosten[1]))
    j = np.concatenate([np.ones((1, *t["stand"].shape[1:])), t["stand"]])
    plus = (j[1:] > j[:-1]).mean(0)
    h = halten(st)
    m = np.stack([calmar(x["monat"], x["dd"]) for x in (mischung(st, on2[:, :, c], kosten) for c in range(on2.shape[2]))], 1)[:, spalte]
    ziel = calmar(h["monat"], h["dd"])
    c, c2 = calmar(t["monat"], t["dd"]), calmar(t2["monat"], t2["dd"])
    nb = [(v, a, s) for v, x in enumerate(auf) for a, s in nachbarn(x)]
    x = rechne(st, [a for _, a, _ in nb], on2, None, spalte[[v for v, _, _ in nb]], kosten=kosten, schwelle2=[s for _, _, s in nb])
    cn = calmar(x["monat"], x["dd"])
    schlechtester = np.stack([cn[:, [i for i, y in enumerate(nb) if y[0] == v]].min(1) for v in range(len(auf))], 1)
    tor = dict(calmar=c > ziel, dd=t["dd"] >= -20, jahre=plus >= 0.60, nachbarn=(c > 0) & (schlechtester >= 0.70 * c), kosten2=c2 > ziel, trades=t["verkaeufe"] >= 30)
    return dict(tor, alle=np.all(list(tor.values()), axis=0), mischung=c > m, mischung2=c2 > m,
                wert=dict(monat=t["monat"], dd=t["dd"], calmar=c, jahre_plus=plus, verkaeufe=t["verkaeufe"], calmar2=c2, calmar_halten=calmar(h["monat"], h["dd"]), calmar_mischung=m, nachbar_min=schlechtester,
                          nachbarn=[(v, a.name, s, cn[:, i]) for i, (v, a, s) in enumerate(nb)], je_jahr=100 * (j[1:] / j[:-1] - 1)))


# ---------------------------------------------------------------------------
# Die Probe
def probenwert(lernen, pruefen) -> tuple[np.ndarray, np.ndarray]:
    """Beste Variante je Fonds: Mittel der zwei Vorsprünge, gezählt nur, wenn beide über null liegen (sonst -inf). Gibt Wert und Nummer zurück."""
    m = np.where(np.minimum(lernen, pruefen) > 0, (np.asarray(lernen) + pruefen) / 2, -np.inf)
    return m.max(1), m.argmax(1)


def anteil(null: np.ndarray, echt: float) -> float:
    """Zufallsanteil: Fonds ohne Können, die mindestens so gut sind. Der echte zählt mit, null Prozent gibt es deshalb nicht."""
    return float((1 + (null >= echt).sum()) / (1 + len(null)))


def ziehe(S: dict, mehr: dict, stueck: str, n: int, saat, plus: float | None = 0.0, mit_gates: bool = False) -> dict:
    """n gewürfelte Fonds mit `plus` % Mehrertrag im Jahr (0 = ohne Können, None = so viel wie der echte). Gibt die Vorsprünge je Zeitraum (n, 10) zurück."""
    rng, mass = np.random.default_rng(saat), {k: massstab(s) for k, s in S.items()}
    out = {k: [] for k in S} | ({"gates": []} if mit_gates else {})
    for a in range(0, n, STAPEL):
        for k, st in S.items():
            je = 12 if st.in_monaten else st.T / st.jahre
            w = fonds_wege(st, wuerfeln(mehr[k], STUECKE[stueck][k], min(STAPEL, n - a), rng) + (mehr[k].mean() if plus is None else plus / 100 / je))
            out[k].append(vorsprung(st, AUF, w, spalte=SPALTE, mass=mass[k]))
            if mit_gates and k == "pruefen":
                out["gates"].append(gates(st, AUF, SPALTE, w)["alle"])
    return {k: np.concatenate(x) for k, x in out.items()}


def eichen(R: dict, n0: int = ZUEGE, n1: int = 500, stufen=STUFEN) -> dict:
    """Ab wie viel Mehrertrag im Jahr findet die Probe einen erfundenen Fonds? Vom echten Fonds werden hier nur die Schwankungen benutzt (Mittel null),
    nie sein Ergebnis und nie seine Reihenfolge. „alt“ ist die Probe nach Suchregel 2 (Vorsprung im schlechteren der beiden Zeiträume)."""
    S = strecken(R)
    mehr = {k: fonds_mehr(s, R) for k, s in S.items()}
    regeln = {"neu": lambda d: probenwert(d["lernen"], d["pruefen"])[0], "alt": lambda d: np.minimum(d["lernen"], d["pruefen"]).max(1),
              "nur Prüfen": lambda d: d["pruefen"].max(1), "nach Jahren": lambda d: ((28 * d["lernen"] + 8 * d["pruefen"]) / 36).max(1)}
    null = {s: ziehe(S, mehr, s, n0, [SAAT, 1, i]) for i, s in enumerate(STUECKE)}
    marke = {k: max(float(np.quantile(f(d), 1 - GRENZE, method="higher")) for d in null.values()) for k, f in regeln.items()}
    out = dict(marke=marke, n0=n0, n1=n1, ohne_koennen={k: null["12 Wochen"][k].mean(0) for k in S}, streuung={k: null["12 Wochen"][k].std(0) for k in S}, stufen={})
    for plus in stufen:
        d = ziehe(S, mehr, "12 Wochen", n1, [SAAT, 2, plus], plus, mit_gates=True)
        w, v = probenwert(d["lernen"], d["pruefen"])
        i = np.arange(n1)
        tor = d["gates"][i, v]
        out["stufen"][str(plus)] = {k: float((f(d) > marke[k]).mean()) for k, f in regeln.items()} | dict(
            gates=float(tor.mean()), alles=float((tor & (w > marke["neu"])).mean()), beide_besser=float(np.isfinite(w).mean()), lernen=d["lernen"].mean(0), pruefen=d["pruefen"].mean(0),
            faelle=dict(variante=v, wert=w, lernen=d["lernen"][i, v], pruefen=d["pruefen"][i, v], gates=tor))
        print(f"  Mehrertrag {plus} % im Jahr: " + ", ".join(f"{k} {100 * x:.0f} %" for k, x in out["stufen"][str(plus)].items() if isinstance(x, float)), flush=True)
    return out


# ---------------------------------------------------------------------------
# Rechnen (erst nach der Anmeldung)
def wege_andere(st: Strecke, name: str) -> tuple[np.ndarray, np.ndarray]:
    on, idt = st.andere[name]
    return on[:, None, None], idt[:, None, None]


def d_gleicher_ruecksetzer(st: Strecke, ziel: float, kosten: float = KOSTEN_A) -> dict:
    """Kandidat D mit so viel Einsatz, dass sein größter Rücksetzer `ziel` erreicht (höchstens voll)."""
    W, h = gewichte(KANDIDAT_D, st.korb), schwelle(KANDIDAT_D)

    def mit(einsatz):
        k = pruefung.konto(W, st.korb, st.von, st.bis, h, kosten, einsatz)
        e = np.concatenate([[1.0], k["_konto"][st.ablesen]])
        return dict(monat=k["monat"], dd=100 * float((e / np.maximum.accumulate(e) - 1).min()), einsatz=einsatz)
    voll, a, b = mit(1.0), 0.0, 1.0
    if voll["dd"] >= ziel:
        return dict(voll=voll, gleich=voll)
    for _ in range(14):
        m = (a + b) / 2
        a, b = (m, b) if mit(m)["dd"] >= ziel else (a, m)
    return dict(voll=voll, gleich=mit(a))


def zeile(st: Strecke, auf, on2, idt2, spalte, kosten, mass, faktor: float = 1.0) -> dict:
    """Alle Aufteilungen in einem Zeitraum: Zahlen in der Größe aus dem Namen und bei gleichem Rücksetzer. faktor 2 = doppelte Kosten (auch für A)."""
    k = tuple(faktor * x for x in kosten)
    n, x = rechne(st, auf, on2, idt2, spalte, kosten=k), gleicher_ruecksetzer(st, auf, on2, idt2, spalte, mass["dd"], kosten=k)
    return dict(monat=n["monat"][0], dd=n["dd"][0], calmar=calmar(n["monat"], n["dd"])[0], gleich=x["monat"][0], lam=x["lam"][0], dd_gleich=x["dd"][0], vorsprung=x["monat"][0] - mass["monat"],
                umsatz_zwei=n["umsatz_zwei"][0], umsatz_a=n["umsatz_a"][0], verkaeufe=n["verkaeufe"][0])


def hauptrechnung(R: dict, kosten_mal=(1, 2)) -> dict:
    """Zehn Varianten mit Trendfonds, dieselben Aufteilungen mit den einfachen Alternativen, D, Halten und „halb Nasdaq, halb Fonds“ ganz ohne Taktik,
    je Zeitraum, mit einfachen und doppelten Kosten."""
    out = {}
    for name, st in strecken(R).items():
        z, wege = {}, fonds_wege(st, fonds_mehr(st, R))
        for f in kosten_mal:
            m = massstab(st, f * KOSTEN_A)
            x = mischung_gleich(st, wege[:, 0], m["dd"], (f * KOSTEN_A, f * KOSTEN_FONDS))
            r = {"mass": m, "fonds": zeile(st, AUF, wege, None, SPALTE, KOSTEN, m, f), "mischung": dict(gleich=x["monat"], lam=x["lam"], vorsprung=x["monat"] - m["monat"])}
            for n in ANDERE:
                r[n] = zeile(st, AUFTEILUNGEN, *wege_andere(st, n), None, (KOSTEN_A, KOSTEN_ETF), m, f)
            d = d_gleicher_ruecksetzer(st, m["dd"], f * KOSTEN_A)
            h = gleicher_ruecksetzer(st, [IMMER], ziel=m["dd"], soll=np.ones(st.T), kosten=(f * KOSTEN_A, 0.0))
            a = rechne(st, [A_VOLL], kosten=(f * KOSTEN_A, 0.0))
            r |= {"d": d | dict(vorsprung=[d["gleich"]["monat"] - m["monat"]]), "a_voll": dict(monat=float(a["monat"][0, 0]), dd=float(a["dd"][0, 0])),
                  "halten": dict(voll=halten(st), gleich=float(h["monat"][0, 0]), lam=float(h["lam"][0, 0]), vorsprung=[float(h["monat"][0, 0]) - m["monat"]])}
            z[str(f)] = r
        out[name] = z
    return out


def echte_vorspruenge(H: dict, wer: str = "fonds", kosten: str = "1") -> tuple[np.ndarray, np.ndarray]:
    return tuple(np.array(H[k][kosten][wer]["vorsprung"], float).reshape(1, -1) for k in ("lernen", "pruefen"))


def waehle(H: dict) -> tuple[int, float]:
    """Kandidat: die Variante mit dem besten Probenwert. Liegt keine in beiden Zeiträumen vor A: die mit dem besten Mittel, Probenwert -inf."""
    L, P = echte_vorspruenge(H)
    w, v = probenwert(L, P)
    return (int(v[0]), float(w[0])) if np.isfinite(w[0]) else (int((L + P)[0].argmax()), float("-inf"))


# ---------------------------------------------------------------------------
# Proben mit dem echten Fonds
def zufallsprobe(R: dict, H: dict, n: int = ZUEGE) -> dict:
    """Fonds ohne Können gegen den echten. Daneben, was die Alternativen, D und Halten in derselben Probe bekämen."""
    S = strecken(R)
    mehr = {k: fonds_mehr(s, R) for k, s in S.items()}
    L, P = echte_vorspruenge(H)
    werte = {"Trendfonds": float(probenwert(L, P)[0][0]), "A unverändert": 0.0} | {b: float(probenwert(*echte_vorspruenge(H, a))[0][0]) for a, b in
                                                                              (*ANDERE.items(), ("d", "Kandidat D"), ("halten", "Nasdaq mit festem Anteil"))}
    out, v = dict(n=n, werte=werte, arten={}), waehle(H)[0]
    for i, s in enumerate(STUECKE):
        d = ziehe(S, mehr, s, n, [SAAT, 1, i])
        w = probenwert(d["lernen"], d["pruefen"])[0]
        out["arten"][s] = dict(p={k: anteil(w, x) for k, x in werte.items()}, marke=float(np.quantile(w, 1 - GRENZE, method="higher")), beide_besser=float(np.isfinite(w).mean()),
                               nur_lernen=anteil(d["lernen"].max(1), float(L.max())), nur_pruefen=anteil(d["pruefen"].max(1), float(P.max())),
                               alt=anteil(np.minimum(d["lernen"], d["pruefen"]).max(1), float(np.minimum(L, P).max())),
                               gewaehlte={k: dict(p=anteil(d[k][:, v], float(x[0, v])), mittel=float(d[k][:, v].mean()), streuung=float(d[k][:, v].std()),
                                                  marke=float(np.quantile(d[k][:, v], 1 - GRENZE, method="higher"))) for k, x in (("lernen", L), ("pruefen", P))})
    # Wie genau kennen wir den Vorsprung? Der echte Fonds mit seinem echten Mehrertrag, neu gewürfelt
    d = ziehe(S, mehr, "12 Wochen", n, [SAAT, 4], None)
    d["mittel"] = (d["lernen"] + d["pruefen"]) / 2
    out["spanne"] = dict(n=n, **{k: np.quantile(x[:, v], (0.05, 0.5, 0.95)) for k, x in d.items()}, ueber_null=float((np.minimum(d["lernen"], d["pruefen"])[:, v] > 0).mean()))
    return out


def falsche_zeit(R: dict, H: dict, n: int = 1000) -> dict:
    """Derselbe Fonds mit demselben Ergebnis, aber im Kreis verschoben (mindestens ein Jahr): Verdient er gerade dann, wenn A es braucht? Nur Bericht."""
    S, rng, v, d = strecken(R), np.random.default_rng([SAAT, 3]), waehle(H)[0], {}
    for k, st in S.items():
        m, jahr = fonds_mehr(st, R), 12 if st.in_monaten else 250
        i = rng.integers(jahr, len(m) - jahr + 1, n)
        d[k] = np.concatenate([vorsprung(st, AUF, fonds_wege(st, np.stack([np.roll(m, x) for x in i[a:a + STAPEL]], 1)), spalte=SPALTE) for a in range(0, n, STAPEL)])
    L, P = echte_vorspruenge(H)
    return dict(n=n, alle=anteil(probenwert(d["lernen"], d["pruefen"])[0], float(probenwert(L, P)[0][0])),
                **{k: dict(p=anteil(d[k][:, v], float(x[0, v])), mitte=float(np.median(d[k][:, v])), echt=float(x[0, v])) for k, x in (("lernen", L), ("pruefen", P))})


# ---------------------------------------------------------------------------
# Einzelheiten zur gewählten Variante
def einzelheiten(R: dict, H: dict, monate=("2011-01", "2018-01")) -> dict:
    v = waehle(H)[0]
    auf, w, S = AUF[v], SPALTE[v], strecken(R)
    lern, st = S["lernen"], S["pruefen"]
    ml, mp, echt = massstab(lern), massstab(st), fonds_mehr(st, R)
    out = dict(variante=NAMEN[v], nummer=v)
    x = gates(st, AUF, SPALTE, fonds_wege(st, echt))
    y = x["wert"]
    out["gates"] = [dict(name=NAMEN[i], **{k: bool(x[k][0, i]) for k in ("calmar", "dd", "jahre", "nachbarn", "kosten2", "trades", "alle", "mischung", "mischung2")}, werte={k: float(y[k][0, i]) for k in (
        "monat", "dd", "calmar", "calmar2", "calmar_mischung", "jahre_plus", "verkaeufe", "nachbar_min")}, calmar_halten=float(y["calmar_halten"])) for i in range(len(AUF))]
    out["nachbarn"] = [dict(name=n, schwelle=s, calmar=float(c[0])) for i, n, s, c in y["nachbarn"] if i == v]
    out["je_jahr"] = {str(j): float(z) for j, z in zip(dict.fromkeys(daten.kalender(st.tage).year), y["je_jahr"][:, 0, v])}

    def eins(s, m, mehr):
        return float(vorsprung(s, [auf], fonds_wege(s, mehr), spalte=[w], mass=m)[0, 0])

    def alle(s, m, mehr):
        return vorsprung(s, AUF, fonds_wege(s, mehr), spalte=SPALTE, mass=m)
    P = alle(st, mp, echt)

    def lernzeit(art, extra=0.0):
        m = fonds_mehr(lern, R, art, extra=extra)
        return dict(vorsprung=eins(lern, ml, m), probenwert=float(probenwert(alle(lern, ml, m), P)[0][0]))
    out["nachbau"] = {a: lernzeit(a) for a in trendfonds.ARTEN}
    out["abschlag_mehr"] = {str(e): lernzeit("streng", e) for e in (1, 2, 3, 4, 5)}
    f = tuple(trendfonds.FONDS)
    out["koerbe"] = {n: eins(st, mp, fonds_mehr(st, R, symbole=s)) for n, s in (("wie gerechnet", f), ("mit vier weiteren Fonds", (*f, *trendfonds.WEITERE)), ("ohne LCSIX (handelt nur Rohstoffe)", tuple(q for q in f if q != "LCSIX")))}
    out["einzeln"] = {s: eins(st, mp, fonds_mehr(st, R, symbole=(s,))) for s in f if trendfonds.lies(s).index[0] < np.datetime64("2013-01-01")}

    # Nachträglich, nur Information: derselbe Fonds mit weniger Gebühren im Jahr. Die neuen ETFs sind billiger als die amerikanischen Fonds im Korb
    def billiger(e):
        a, b = alle(lern, ml, fonds_mehr(lern, R) + e / 1200), alle(st, mp, echt + e / 100 * st.jahre / st.T)
        t = gates(st, AUF, SPALTE, fonds_wege(st, echt + e / 100 * st.jahre / st.T))
        return dict(lernen=float(a[0, v]), pruefen=float(b[0, v]), probenwert=float(probenwert(a, b)[0][0]), calmar=float(t["wert"]["calmar"][0, v]), calmar2=float(t["wert"]["calmar2"][0, v]), gates=bool(t["alle"][0, v]))
    out["billiger"] = {str(e): billiger(e) for e in (0.0, 0.5, 1.0, 2.0)}
    # Nachträglich, nur Information: Was bekäme A allein beim Gate „doppelte Kosten“, je nach Größe? Und wie oft wird der Fonds überhaupt gehandelt?
    out["a_allein"] = {str(e): [float(calmar(x["monat"], x["dd"])[0, 0]) for x in (rechne(st, [Aufteilung("nur A", e)], kosten=(m * KOSTEN_A, 0.0)) for m in (1, 2))] for e in (1.0, auf.einsatz, 0.5)}
    out["fonds_auftraege"] = len([1 for _, anlage, _ in einfach(st, auf, fonds_wege(st, echt)[:, 0, w])["auftraege"] if anlage == 2])
    out["gleichlauf"] = {"lernen": gleichlauf(lern, fonds_mehr(lern, R)), "pruefen": gleichlauf(st, echt)}
    # Jahrzehnte: jedes für sich mit frischem Konto, Maßstab ist A mit halbem Einsatz in derselben Zeit. Alles aus dem Nachbau und an Monatsenden abgelesen
    lang = strecke(R, "1985–2020, Nachbau", Korb(anleger_de(R)), LERNEN[0], PRUEFEN[1], True)
    ml_lang, out["jahrzehnte"] = fonds_mehr(lang, R), {}
    for n, von, bis in JAHRZEHNTE:
        s = lang.teil(von, bis)
        a = int(lang.monat[int(np.searchsorted(lang.tage, s.tage[0]))])
        out["jahrzehnte"][n] = _abschnitt(s, ml_lang[a:a + int(s.monat[-1]) + 1], auf, w)
    # Krisen: durchlaufende Konten in der Größe aus dem Namen
    out["krisen"] = {n: _krise(*((lang, ml_lang) if bis < "2013" else (st, echt)), auf, w, von, bis) for n, von, bis in KRISEN}
    out["vergleich"] = {"pruefen": vergleich(st, echt, auf, w), "lang": vergleich(lang, ml_lang, auf, w)}
    out["startmonate"] = startmonate(R, auf, w, *monate)
    out["handelszeit"] = handelszeit(st, auf, w, fonds_wege(st, echt))
    return out


def gleichlauf(s: Strecke, mehr: np.ndarray) -> dict:
    """Korrelation der Monatsergebnisse des Fonds (Dollar, Euro) mit A und mit dem Nasdaq in Euro (1 = immer gemeinsam, 0 = unabhängig), dazu seine Schwankung in % pro Jahr."""
    ende = np.flatnonzero(np.concatenate([s.monat[1:] != s.monat[:-1], [True]]))
    f = np.cumprod(fonds_wege(s, mehr)[:, 0], 0)[ende]
    x = {"A": rechne(s, [A_VOLL], stand_an="alle")["stand"][ende, 0, 0], "Nasdaq": np.cumprod(s.on * s.idt)[ende]}
    r = f[1:] / f[:-1]
    return {k: [float(np.corrcoef(y[1:] / y[:-1], r[:, c])[0, 1]) for c in (0, 1)] for k, y in x.items()} | {"schwankung": (100 * r.std(0, ddof=1) * 12 ** 0.5).tolist()}


def vergleich(s: Strecke, mehr: np.ndarray, auf: Aufteilung, w: int) -> dict:
    """Ø Monat, größter Rücksetzer und Calmar in der Größe aus dem Namen, dazu dieselbe Aufteilung mit den Alternativen, A, D und Halten in derselben Zeit."""
    x = {"mit Trendfonds": rechne(s, [auf], fonds_wege(s, mehr), None, [w])} | {f"mit {n}": rechne(s, [auf], *wege_andere(s, a), None, kosten=(KOSTEN_A, KOSTEN_ETF)) for a, n in ANDERE.items()}
    x |= {"Kandidat A": rechne(s, [A_VOLL]), "A mit halbem Einsatz": rechne(s, [NUR_A]), "Kandidat D": d_gleicher_ruecksetzer(s, -99.0)["voll"], "Nasdaq halten": halten(s)}
    return {k: dict(monat=float(np.ravel(y["monat"])[0]), dd=float(np.ravel(y["dd"])[0]), calmar=float(np.ravel(calmar(y["monat"], y["dd"]))[0])) for k, y in x.items()}


def _abschnitt(s: Strecke, mehr: np.ndarray, auf: Aufteilung, w: int) -> dict:
    m = massstab(s)

    def kurz(x):
        return dict(monat=float(x["monat"][0, 0]), dd=float(x["dd"][0, 0]), vorsprung=float(x["monat"][0, 0]) - m["monat"])
    out = {"mass": m, "fonds": kurz(gleicher_ruecksetzer(s, [auf], fonds_wege(s, mehr), None, [w], m["dd"]))}
    return out | {a: kurz(gleicher_ruecksetzer(s, [auf], *wege_andere(s, a), None, m["dd"], kosten=(KOSTEN_A, KOSTEN_ETF))) for a in ANDERE}


def _krise(s: Strecke, mehr: np.ndarray, auf: Aufteilung, w: int, von: str, bis: str) -> dict:
    """Ergebnis und größter Rücksetzer im Fenster, dazu was der Fonds allein brachte."""
    wege, out = fonds_wege(s, mehr), {}
    i = rechner.zeitraum(s.tage, von, bis)
    konten = {"nur A, gleich groß": (Aufteilung("nur A", auf.einsatz), None, None, None), "mit Trendfonds": (auf, wege, None, [w])} | {f"mit {ANDERE[a]}": (auf, *wege_andere(s, a), None) for a in ANDERE}
    for k, (a, on2, idt2, sp) in konten.items():
        e = rechne(s, [a], on2, idt2, sp, stand_an="alle", kosten=(KOSTEN_A, KOSTEN_FONDS if idt2 is None else KOSTEN_ETF))["stand"][:, 0, 0]
        e = np.concatenate([[e[i.start - 1]], e[i][s.ablesen[i]]])
        out[k] = [100 * float(e[-1] / e[0] - 1), 100 * float((e / np.maximum.accumulate(e) - 1).min())]
    return out | {f"der Fonds allein, {WAEHRUNG[c]}": [100 * float(np.prod(wege[i, 0, c]) - 1), None] for c in (0, 1)}


def startmonate(R: dict, auf: Aufteilung, w: int, erster="2011-01", letzter="2018-01") -> dict:
    """Jeder Monat ist einmal der Anfang, das Ende ist immer Dezember 2020: gegen Halten (das Gate), gegen Halten und Mischung und gegen A bei gleichem Rücksetzer."""
    ganz = strecke(R, "ab 2011", Korb(handelswelt(R)), f"{erster}-01", PRUEFEN[1], False)
    wege, z = fonds_wege(ganz, fonds_mehr(ganz, R)), []
    for m in np.arange(np.datetime64(erster, "M"), np.datetime64(letzter, "M") + np.timedelta64(1, "M")):
        s = ganz.teil(f"{m}-01", PRUEFEN[1])
        x, a = wege[-s.T:, :, [w]], massstab(s)
        z.append([float(np.ravel(calmar(y["monat"], y["dd"]))[0]) for y in (rechne(s, [auf], x), rechne(s, [auf], x, kosten=(2 * KOSTEN_A, 2 * KOSTEN_FONDS)), halten(s), mischung(s, x[:, :, 0]), a)]
                 + [float(vorsprung(s, [auf], x, mass=a)[0, 0])])
    z = np.array(z)
    return dict(zahl=len(z), halten=int((z[:, 0] > z[:, 2]).sum()), halten2=int((z[:, 1] > z[:, 2]).sum()), mischung=int((z[:, 0] > z[:, 2:4].max(1)).sum()), a_halten=int((z[:, 4] > z[:, 2]).sum()),
                gegen_a=int((z[:, 5] > 0).sum()), vorsprung=[float(z[:, 5].min()), float(np.median(z[:, 5])), float(z[:, 5].max())])


def handelszeit(st: Strecke, auf: Aufteilung, w: int, wege: np.ndarray) -> dict:
    """A zur Eröffnung (Regel), zum Schluss desselben Tages, einen Tag später. Der Fonds wird immer zum Schluss gerechnet."""
    arten = {"Eröffnung (Regel)": st, "Schluss desselben Tages": replace(st, on=st.on * st.idt, idt=np.ones(st.T)), "einen Tag später": replace(st, soll=np.concatenate([st.soll[:1], st.soll[:-1]]))}
    out = {}
    for n, s in arten.items():
        x, m = rechne(s, [auf], wege, spalte=[w]), massstab(s)
        out[n] = dict(monat=float(x["monat"][0, 0]), dd=float(x["dd"][0, 0]), calmar=float(calmar(x["monat"], x["dd"])[0, 0]), a=m, vorsprung=float(vorsprung(s, [auf], wege, spalte=[w], mass=m)[0, 0]))
    return out


# ---------------------------------------------------------------------------
def urteil(H: dict, E: dict, Z: dict) -> dict:
    """Die vorab angemeldeten Bedingungen. Nur wenn alle gelten, darf das Siegel auf."""
    v, wert = waehle(H)
    L, P = echte_vorspruenge(H)
    i = v % len(AUFTEILUNGEN)                                                    # dieselbe Aufteilung bei den Alternativen
    a = {n: [float(x[0, i]) for x in echte_vorspruenge(H, n)] for n in ANDERE}
    c = all(x["mit Trendfonds"]["calmar"] > x["Kandidat A"]["calmar"] for x in E["vergleich"].values())
    out = {"alle sechs Gates 2013–2020": bool(E["gates"][v]["alle"]),
           "besser als A: bei gleichem Rücksetzer in beiden Zeiträumen (Lernen auch mit dem Nachbau „index“), dazu höherer Calmar 2013–2020 und 1985–2020": bool(wert > 0 and c and E["nachbau"]["index"]["vorsprung"] > 0),
           "Zufallsprobe höchstens 5 %, beide Stücklängen": bool(all(x["p"]["Trendfonds"] <= GRENZE for x in Z["arten"].values())),
           "in beiden Zeiträumen besser als mit Geldmarkt": bool(L[0, v] > a["geldmarkt"][0] and P[0, v] > a["geldmarkt"][1]),
           "im Mittel besser als mit Gold und mit US-Anleihen": bool((L + P)[0, v] / 2 > max(sum(a["gold"]), sum(a["anleihen"])) / 2)}
    return dict(variante=NAMEN[v], vorsprung=[float(L[0, v]), float(P[0, v])], bedingungen=out, siegel_auf=all(out.values()))


def alle_bedingungen(H: dict, C: dict) -> dict:
    """Wie oft hätten die erfundenen Fonds aus der Eichung ALLE Bedingungen geschafft, auch die Vergleiche mit den einfachen Alternativen? Nur Bericht."""
    n, out = len(AUFTEILUNGEN), {}
    L, P = ({a: echte_vorspruenge(H, a)[k][0] for a in ANDERE} for k in (0, 1))
    for stufe, x in C["stufen"].items():
        f = {k: np.array(y) for k, y in x["faelle"].items()}
        i = f["variante"].astype(int) % n
        geld = (f["lernen"] > L["geldmarkt"][i]) & (f["pruefen"] > P["geldmarkt"][i])
        rest = f["lernen"] + f["pruefen"] > np.maximum(L["gold"] + P["gold"], L["anleihen"] + P["anleihen"])[i]
        out[stufe] = float(((f["wert"] > C["marke"]["neu"]) & f["gates"].astype(bool) & geld & rest).mean())
    return out


def angemeldet(pfad: Path = PROTOKOLL) -> bool:
    """Steht die Familie schon im Suchprotokoll? Vorher wird keine Taktik gerechnet."""
    with pfad.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def schlicht(x):
    """Alles in Listen, Zahlen und Texte verwandeln, damit es als JSON gespeichert werden kann."""
    if isinstance(x, dict):
        return {str(k): schlicht(y) for k, y in x.items()}
    if isinstance(x, (list, tuple)):
        return [schlicht(y) for y in x]
    return x.tolist() if isinstance(x, (np.ndarray, np.generic)) else x


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritt = ((argv if argv is not None else sys.argv[1:]) or ["text"])[0]
    if schritt not in ("eichen", "rechnen", "probe", "text", "alles"):
        raise SystemExit(__doc__)
    R, t0 = daten.reihen(), time.time()

    def sichern(name, d):
        d = schlicht(d)
        protokoll.speichere(FAMILIE, name, d)
        print(f"{name}: fertig ({time.time() - t0:.0f} s)", flush=True)
        return d
    if schritt in ("eichen", "alles"):
        e = sichern("eichung", eichen(R))
        print("95-%-Marken:", {k: round(v, 3) for k, v in e["marke"].items()})
    if schritt != "eichen" and not angemeldet():
        raise SystemExit(f"„{IM_PROTOKOLL}“ steht noch nicht in suchprotokoll.csv. Erst anmelden, dann rechnen.")
    if schritt in ("rechnen", "alles"):
        H = sichern("haupt", hauptrechnung(R))
        sichern("einzelheiten", einzelheiten(R, H))
    if schritt in ("probe", "alles"):
        H = protokoll.lade(FAMILIE, "haupt")
        sichern("zufall", zufallsprobe(R, H))
        sichern("falsche_zeit", falsche_zeit(R, H))
    if schritt in ("text", "alles"):
        from sim.suche.runde6_text import text
        print(text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
