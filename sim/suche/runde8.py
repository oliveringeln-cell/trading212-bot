"""Suche 8: ein kleiner Platz für Bitcoin neben Kandidat A (Bericht: gemeinsam/wissen/taktik-suche-8.md).

  python -m sim.suche.bitcoin            Daten holen (einmal, nur bis Ende 2020), Güte und Jahreszahlen zeigen
  python -m sim.suche.runde8 eichen      finden die Proben einen erfundenen Markt mit echtem Vorteil? Nur erfundene Märkte, darf vor der Anmeldung laufen
  python -m sim.suche.runde8 rechnen     Varianten, Alternativen, Abschlag auf den Kursanstieg, Gates, Pflichtangaben (erst nach der Anmeldung)
  python -m sim.suche.runde8 probe       die zwei Proben mit dem echten Bitcoin
  python -m sim.suche.runde8 welten      Was wäre, wenn Bitcoin nur noch wenig steigt oder nur schwankt? Neu gewürfelte Wochen
  python -m sim.suche.runde8 text        alle Tabellen des Berichts als Markdown (runde8_text.py)
  python -m sim.suche.runde8 alles       alles nacheinander

Zwei Proben:
  (a) Bitcoin ohne Aufschlag   dieselben Wochen, neu gewürfelt, im Durchschnitt nur noch so gut wie der US-Geldmarkt. A bleibt echt. Wie oft ist der Vorsprung vor A
                               mindestens so groß wie mit dem echten Bitcoin?
  (b) richtige Zeit            das echte Bitcoin, aber das Soll der Regel in jeder Hälfte im Kreis verschoben: genauso viel Bitcoin, nur zu anderen Zeiten.
"""
from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

import numpy as np

from sim.suche import bitcoin as bc
from sim.suche import daten, protokoll, pruefung, rechner
from sim.suche import zweiter_platz as zp
from sim.suche.bausteine import schwankung, trend
from sim.suche.bitcoin import DRITTEL, WIE_A, Regel
from sim.suche.runde6 import anteil, calmar, halten, schlicht
from sim.suche.standbein import KOSTEN_A, KOSTEN_ETF, strecke
from sim.suche.welten import Korb, handelswelt
from sim.suche.zweiter_platz import KOSTEN, NUR_A, Platz, Wege

FAMILIE = "bitcoin_neben_a"
IM_PROTOKOLL = "Zweites Standbein (Bitcoin)"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
PRUEFEN, GANZ, HAELFTEN, SEIT_2012 = pruefung.PRUEFEN, "2013–2020", ("2013–2016", "2017–2020"), "seit Juni 2012"
ZEITEN = {GANZ: PRUEFEN, HAELFTEN[0]: ("2013-01-01", "2016-12-31"), HAELFTEN[1]: ("2017-01-01", "2020-12-31")}
LANG = ("2012-06-01", PRUEFEN[1])                       # so weit reichen die Daten zurück: Erst dann gibt es Bitcoins 200-Tage-Durchschnitt
VARIANTEN = [Platz("mit Bremse, Platz 10 %", 0.10, 0), Platz("mit Bremse, Platz 20 %", 0.20, 0), Platz("mit Bremse, Platz 30 %", 0.30, 0),
             Platz("nur Drittel, Platz 3 %", 0.03, 1), Platz("nur Drittel, Platz 6 %", 0.06, 1), Platz("nur Drittel, Platz 10 %", 0.10, 1)]
KANDIDAT = 1                                            # die Mitte der ersten Gruppe, vor jeder Rechnung festgelegt
A_VOLL = Platz("A voll", 0.0, einsatz=1.0)
STUECKE = {"4 Wochen": 4, "12 Wochen": 12}
GRENZE, SAAT, STAPEL = 0.05, 8, 250                     # Stapel klein lassen: Ab 32.768 Konten auf einmal überschriebe altes numpy unter Python 3.14 Zwischenwerte (fallen.md)
ZUEGE, ABSTAND = 2000, 63                               # Zufallsmärkte je Stücklänge, kleinste Verschiebung in Handelstagen (ein Vierteljahr)

# Nachbarn für das Gate: ein Schritt höher und tiefer im Raster von A (familien/trend_schwankung.py), dazu die Schwelle halb und doppelt und der Platz ein Viertel kleiner
# und größer. Nicht der halbe Platz: Halb so viel Bitcoin bringt halb so viel, daran scheiterten in der Eichung gerade die besten erfundenen Regeln (44 statt 100 %)
NACHBAR_REGELN = {0: (Regel((50, 100, 150)), Regel((100, 150, 200)), Regel(fenster=10), Regel(fenster=40), Regel(ziel=15), Regel(ziel=25)),
                  1: (Regel((50, 100, 150), ziel=None), Regel((100, 150, 200), ziel=None))}
REGELN = (WIE_A, DRITTEL, *NACHBAR_REGELN[0], *NACHBAR_REGELN[1])

ANTEILE = (1.0, 0.5, 0.25, 0.0)                         # so viel behält Bitcoin von seinem Mehrertrag
ANDERE = {"Gold (4GLD)": "gold", "S&P 500 (SXR8)": "sp500", "Geldmarkt (XEON)": "geldmarkt"}       # Name -> Rolle in der Handelswelt
OHNE = {"ohne 2013": ("2014–2016", "2014-01-01", "2016-12-31"), "ohne 2017": ("2018–2020", "2018-01-01", "2020-12-31")}
STUFEN = (-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5)                           # Kursanstieg im Jahr in den Zufallswelten


# ---------------------------------------------------------------------------
# Alles, was alle Rechnungen brauchen
class Lage:
    def __init__(self, R: dict):
        self.R, self.echt = R, bc.kurse(bc.lies("BITSTAMP_1h"))
        self.lang = strecke(R, SEIT_2012, Korb(handelswelt(R)), *LANG, False)
        self.st = {n: self.lang.teil(*z) for n, z in ZEITEN.items()}
        self.mass = {n: zp.massstab(s) for n, s in self.st.items()}
        self.halten = {n: halten(s) for n, s in self.st.items()}
        self.zins = bc.zins_je_werktag(self.echt, R)
        z = bc._bereich(self.echt, *PRUEFEN)
        self.zins_jahr = float(self.zins[z].sum() / (self.echt.stunden[z].sum() / bc.JAHR_H))
        # erfundene Märkte: Kalender ab Montag, 2.1.2012 (ein Jahr Vorlauf für den 200-Tage-Durchschnitt), Wochen aus 2013–2020
        self.kalender = bc.ab_montag(self.echt, "2012-01-01")
        self.wochen, self.stunden = bc.topf(self.echt, *PRUEFEN)

    def erfunden(self, n: int, stueck: int, rng, mehr: float = 0.0, hub: float = 0.0, phase: float = 26) -> np.ndarray:
        """n Märkte aus Bitcoins Wochen, Schritte (W,3,n). mehr: durchschnittlicher Mehrertrag im Jahr über den US-Geldmarkt (0,5 = 50 %).
        hub: in guten Phasen steigt der Markt um so viel im Jahr mehr, in schlechten um so viel weniger (Logarithmus), eine Phase dauert im Mittel `phase` Wochen."""
        x, W = bc.mit_mehrertrag(self.wochen, self.stunden, self.zins_jahr, mehr), len(self.kalender.tage)
        wochen = -(-W // bc.WOCHE)
        y = bc.zusammensetzen(x, bc.wochen_ziehen(len(x), wochen, stueck, n, rng), W)
        if hub:
            v = np.repeat(bc.phasen(wochen, n, phase, rng), bc.WOCHE, 0)[:W]
            y = np.add(y, np.multiply(hub / bc.JAHR_H * self.kalender.stunden[:, :, None], v[:, None, :]))
        return y

    def wege_erfunden(self, schritte: np.ndarray, regeln=(WIE_A, DRITTEL), voraus: int = 0) -> Wege:
        """voraus: Die Regel kennt die Kurse schon so viele Werktage früher (nur für die Eichung)."""
        s22 = None
        if voraus:
            s = bc.soll(bc.verlauf(schritte)[2], regeln)
            s22 = np.concatenate([s[voraus:], np.repeat(s[-1:], voraus, 0)])
        return bc.wege(self.kalender, schritte, self.st[GANZ], self.R, regeln=regeln, soll22=s22)

    def teile(self, w: Wege) -> dict:
        """Wege ab 2013 auf die drei Zeiträume verteilen."""
        return {n: w.tage(rechner.zeitraum(self.st[GANZ].tage, *z)) for n, z in ZEITEN.items()}

    def vorsprung(self, w: Wege, V=VARIANTEN) -> dict:
        """Vorsprung vor A bei gleichem größten Rücksetzer je Zeitraum, (N,V)."""
        return {n: zp.vorsprung(self.st[n], V, x, self.mass[n]) for n, x in self.teile(w).items()}


class Echt:
    """Das echte Bitcoin auf allen Zeiträumen. schritte: veränderte Kurse (Abschlag, ohne beste Tage), (W,3) oder (W,3,N)."""

    def __init__(self, L: Lage, schritte=None, gebuehr: float = bc.GEBUEHR, regeln=(WIE_A, DRITTEL), soll22=None):
        self.L = L
        self.w = bc.wege(L.echt, L.echt.schritte if schritte is None else schritte, L.lang, L.R, gebuehr, regeln, soll22)

    def zeit(self, von, bis):
        """(Strecke, Wege) für einen beliebigen Abschnitt, mit frischem Konto."""
        return self.L.lang.teil(von, bis), self.w.tage(rechner.zeitraum(self.L.lang.tage, von, bis))

    def __getitem__(self, name):
        return (self.L.lang, self.w) if name == SEIT_2012 else self.zeit(*ZEITEN[name])

    def vorsprung(self, name, V=VARIANTEN, **kw) -> np.ndarray:
        st, w = self[name]
        return zp.vorsprung(st, V, w, **kw)


# ---------------------------------------------------------------------------
# Gates, für viele Märkte auf einmal
def regelname(q: Regel) -> str:
    """Was an dieser Regel anders ist als bei A."""
    t = ["Durchschnitte " + "/".join(map(str, q.laengen))] if q.laengen != WIE_A.laengen else []
    if q.fenster != WIE_A.fenster:
        t.append(f"Schwankung aus {q.fenster} Tagen")
    if q.ziel not in (None, WIE_A.ziel):
        t.append(f"Ziel {q.ziel:g} %")
    return ", ".join(t) or ("Regel von A" if q.ziel else "nur Drittel")


def nachbarn(p: Platz) -> list[Platz]:
    ab = 2 + (len(NACHBAR_REGELN[0]) if p.regel else 0)
    return ([Platz(f"Platz {100 * f * p.platz:g} %", f * p.platz, p.regel) for f in (0.75, 1.25)] + [Platz(f"Schwelle {100 * h:g} % des Platzes", p.platz, p.regel, schwelle=h) for h in (0.05, 0.20)]
            + [Platz(regelname(REGELN[i]), p.platz, i) for i in range(ab, ab + len(NACHBAR_REGELN[p.regel]))])


def gates(L: Lage, w: Wege, V=VARIANTEN, zeit: str = GANZ) -> dict:
    """Die sechs Gates aus suchregeln.md für jeden Platz und jeden Markt, (N,V), in der Größe aus dem Namen. w braucht alle Spalten aus REGELN."""
    st, h = L.st[zeit], L.halten[zeit]
    jahr = daten.kalender(st.tage).year.to_numpy()
    t = zp.rechne(st, V, w, stand_an=np.flatnonzero(np.concatenate([jahr[1:] != jahr[:-1], [True]])))
    t2 = zp.rechne(st, V, w, kosten=(2 * KOSTEN[0], 2 * KOSTEN[1]))
    j = np.concatenate([np.ones((1, *t["stand"].shape[1:])), t["stand"]])
    c, c2, ziel = calmar(t["monat"], t["dd"]), calmar(t2["monat"], t2["dd"]), float(calmar(h["monat"], h["dd"]))
    nb = [(v, p) for v, x in enumerate(V) for p in nachbarn(x)]
    x = zp.rechne(st, [p for _, p in nb], w)
    cn = calmar(x["monat"], x["dd"])
    schwach = np.stack([cn[:, [i for i, y in enumerate(nb) if y[0] == v]].min(1) for v in range(len(V))], 1)
    plus = (j[1:] > j[:-1]).mean(0)
    tor = dict(calmar=c > ziel, dd=t["dd"] >= -20, jahre=plus >= 0.60, nachbarn=(c > 0) & (schwach >= 0.70 * c), kosten2=c2 > ziel, trades=t["verkaeufe"] >= 30)
    return dict(tor, alle=np.all(list(tor.values()), axis=0),
                wert=dict(monat=t["monat"], dd=t["dd"], calmar=c, calmar2=c2, jahre_plus=plus, verkaeufe=t["verkaeufe"], calmar_halten=ziel, nachbar_min=schwach,
                          nachbarn=[(v, p.name, cn[:, i]) for i, (v, p) in enumerate(nb)], je_jahr=100 * (j[1:] / j[:-1] - 1)))


def a_calmar(L: Lage, st=None) -> float:
    """Der höhere Calmar von A mit vollem und mit halbem Einsatz."""
    x = zp.rechne(L.st[GANZ] if st is None else st, [A_VOLL, NUR_A])
    return float(calmar(x["monat"], x["dd"]).max())


# ---------------------------------------------------------------------------
# Probe (a): Bitcoin ohne Aufschlag
def statistik(V: dict) -> dict:
    """Woran man den Vorsprung messen könnte, je (N,V). Entschieden wird mit der ganzen Zeit, sie findet einen echten Vorteil am häufigsten (Eichung)."""
    h = np.stack([V[n] for n in HAELFTEN])
    return {"ganze Zeit": V[GANZ], "schlechtere Hälfte": h.min(0), "Mittel, beide über null": np.where(h.min(0) > 0, h.mean(0), -np.inf)}


def ziehe(L: Lage, n: int, stueck: int, saat, **kw) -> dict:
    rng, out = np.random.default_rng(saat), []
    for a in range(0, n, STAPEL):
        out.append(L.vorsprung(L.wege_erfunden(L.erfunden(min(STAPEL, n - a), stueck, rng, **kw))))
    return {k: np.concatenate([x[k] for x in out]) for k in out[0]}


# ---------------------------------------------------------------------------
# Probe (b): genauso viel Bitcoin, nur zur falschen Zeit
def zur_falschen_zeit(st, w: Wege, V, mass: dict, schritt: int = 1, fest: np.ndarray | None = None) -> np.ndarray:
    """Vorsprung für jede Verschiebung des Solls im Kreis, (Märkte, Verschiebungen, V). Kleinste Verschiebung: ein Vierteljahr in beide Richtungen.
    fest: (T,Regeln), ein Teil des Solls, der nicht mitwandert (zum Beispiel die Bremse). Er wird mit dem verschobenen Teil malgenommen."""
    i = np.arange(ABSTAND, st.T - ABSTAND + 1, schritt)
    M, S, je = w.N, len(i), max(1, 1000 // len(i))
    woher = (np.arange(st.T)[:, None] - i[None, :]) % st.T                               # (T,S)
    out = []
    for a in range(0, M, je):
        m = np.arange(a, min(a + je, M))
        s = np.concatenate([w.soll[:, n][woher] for n in m], 1)
        if fest is not None:
            s = np.multiply(s, fest[:, None])
        q = Wege(np.repeat(w.on[:, m], S, 1), np.repeat(w.idt[:, m], S, 1), s)
        out.append(np.concatenate([zp.vorsprung(st, V, q.maerkte(np.arange(b, min(b + 1000, q.N))), mass) for b in range(0, q.N, 1000)]).reshape(len(m), S, len(V)))
    return np.concatenate(out)


def p_verschoben(falsch: dict, echt: dict) -> dict:
    """Anteil der Verschiebungen, die mindestens so gut sind (die echte zählt mit). falsch[Hälfte]: (S,), echt[Hälfte]: Zahl. „beide“: Die schlechtere Hälfte zählt, über alle
    Paare von Verschiebungen. „mittel“: Durchschnitt der zwei Hälften, ebenfalls über alle Paare."""
    a, b = (np.sort(np.append(falsch[h], echt[h])) for h in HAELFTEN)
    x, y = (echt[h] for h in HAELFTEN)
    m = min(x, y)
    paare = (len(b) - np.searchsorted(b, x + y - a - 1e-12)).sum() / (len(a) * len(b))
    return {HAELFTEN[0]: anteil(falsch[HAELFTEN[0]], x), HAELFTEN[1]: anteil(falsch[HAELFTEN[1]], y), "beide": float((a >= m).mean() * (b >= m).mean()), "mittel": float(paare)}


# ---------------------------------------------------------------------------
# Eichung: nur erfundene Märkte. Vom echten Bitcoin werden hier nur die Schwankungen benutzt, nie sein Ergebnis und nie seine Reihenfolge
def beste_andere(L: Lage, p: Platz) -> float:
    """Vorsprung der besten Alternative ohne Bitcoin im selben Platz, 2013–2020."""
    st = L.st[GANZ]
    return float(zp.vorsprung(st, [p], andere_wege(L)[1].tage(rechner.zeitraum(L.lang.tage, st.von, st.bis)), L.mass[GANZ], kosten=(KOSTEN[0], KOSTEN_ETF)).max())


def kette(L: Lage, n: int, saat, marke: dict, stueck: int = 4, voraus: int = 0, schritt: int = 10, **kw) -> dict:
    """Die Bedingungen für das Siegel an n erfundenen Märkten, nur mit dem Kandidaten. Gibt je Bedingung den Anteil der Märkte, die sie schaffen.
    Es fehlt nur der Calmar seit Juni 2012: Die erfundenen Märkte haben erst ab 2013 ein Soll."""
    rng, V = np.random.default_rng(saat), [VARIANTEN[KANDIDAT]]
    y = L.erfunden(n, stueck, rng, **kw)
    w = L.wege_erfunden(y, REGELN, voraus)
    v = L.vorsprung(w, V)
    s = {k: x[:, 0] for k, x in statistik(v).items()}
    T = L.teile(w)
    falsch = {h: zur_falschen_zeit(L.st[h], T[h], V, L.mass[h], schritt)[:, :, 0] for h in HAELFTEN}
    p = [p_verschoben({h: falsch[h][i] for h in HAELFTEN}, {h: v[h][i, 0] for h in HAELFTEN}) for i in range(n)]
    # halber Mehrertrag: jedem Markt die Hälfte seines eigenen Mehrertrags nehmen
    z = bc._bereich(L.kalender, *PRUEFEN)
    je = np.divide(L.kalender.stunden[z].sum(1), bc.JAHR_H)[:, None]
    r, zins = y[z].sum(1), L.zins_jahr * je

    def mehr(c):
        return (np.exp(np.subtract(r, je * c)) - 1 - zins).sum(0) / je.sum()
    ganz, a, b = mehr(np.zeros(n)), np.full(n, -5.0), np.full(n, 20.0)
    for _ in range(60):
        m = (a + b) / 2
        zu_viel = mehr(m) > ganz / 2
        a, b = np.where(zu_viel, m, a), np.where(zu_viel, b, m)
    halb = L.vorsprung(L.wege_erfunden(np.subtract(y, np.multiply(np.divide(L.kalender.stunden, bc.JAHR_H)[:, :, None], (a + b) / 2)), voraus=voraus), V)
    # jedem Markt seine 20 besten Tage nehmen, danach ein ganzes Jahr
    y2 = y.copy()
    y2[z.start + np.argsort(y[z].sum(1), axis=0)[-20:], :, np.arange(n)] = 0.0
    ohne = L.vorsprung(L.wege_erfunden(y2, voraus=voraus), V)
    rest = np.minimum(*(ohne[h][:, 0] for h in HAELFTEN)) > 0
    for _, von, bis in OHNE.values():
        rest &= zp.vorsprung(L.lang.teil(von, bis), V, w.tage(rechner.zeitraum(L.st[GANZ].tage, von, bis)))[:, 0] > 0
    # denselben Markt einfach halten, im Durchschnitt genauso viel davon
    st = L.st[GANZ]
    b = zp.rechne(st, V, w, buch=True)
    menge = np.divide(b["zwei_nach"], b["konto9"])[:, :, 0].mean(0) / V[0].platz
    halt = zp.vorsprung(st, V, Wege(w.on, w.idt, np.broadcast_to(menge, (st.T, n))[:, :, None]), L.mass[GANZ])[:, 0]
    vorn = v[GANZ][:, 0] > np.maximum(halt, beste_andere(L, V[0]))
    g = gates(L, w, V)
    beide, gut = s["schlechtere Hälfte"] > 0, np.minimum(*(halb[h][:, 0] for h in HAELFTEN)) > 0
    c, pa, pb = g["wert"]["calmar"][:, 0] > a_calmar(L), s["ganze Zeit"] > marke["ganze Zeit"], np.array([x["beide"] <= GRENZE for x in p])
    aus = {"besser als A in beiden Hälften": beide, "sechs Gates": g["alle"][:, 0], "Calmar über A": c, "Probe (a)": pa, "Probe (b)": pb, "halber Mehrertrag, beide Hälften": gut,
           "ohne beste Tage, 2013, 2017": rest, "besser als jede Alternative": vorn, "alles zusammen": beide & g["alle"][:, 0] & c & pa & pb & gut & rest & vorn, **{f"Gate {k}": g[k][:, 0] for k in ("calmar", "dd", "jahre", "nachbarn", "kosten2", "trades")},
           **{f"(a) {k}": s[k] > marke[k] for k in s}, **{f"(b) {k}": np.array([x[k] <= GRENZE for x in p]) for k in ("beide", "mittel", *HAELFTEN)}}
    return dict(anteile={k: float(x.mean()) for k, x in aus.items()}, mehrertrag=[float(q) for q in np.quantile(ganz, (0.05, 0.5, 0.95))], vorsprung={k: float(np.median(x)) for k, x in v.items()})


FAELLE = {"kein Vorteil, 1-Wochen-Stücke": dict(stueck=1), "kein Vorteil, 4-Wochen-Stücke": {}, "Phasen ±100 %": dict(hub=1.0), "Phasen ±200 %": dict(hub=2.0), "lange Phasen ±100 %": dict(hub=1.0, phase=52),
          "lange Phasen ±150 %": dict(hub=1.5, phase=52), "lange Phasen ±200 %": dict(hub=2.0, phase=52), "nur Anstieg, 65 %": dict(mehr=0.65), "nur Anstieg, 130 %": dict(mehr=1.3), "Anstieg 130 % und Phasen ±100 %": dict(mehr=1.3, hub=1.0),
          "Anstieg 130 % und lange Phasen ±100 %": dict(mehr=1.3, hub=1.0, phase=52), "Anstieg 130 % und lange Phasen ±200 %": dict(mehr=1.3, hub=2.0, phase=52),
          "Regel weiß 5 Tage voraus": dict(voraus=5), "Regel weiß 10 Tage voraus": dict(voraus=10), "Regel weiß 20 Tage voraus": dict(voraus=20),
          "Anstieg 130 %, Regel weiß 5 Tage voraus": dict(mehr=1.3, voraus=5), "Anstieg 130 %, Regel weiß 20 Tage voraus": dict(mehr=1.3, voraus=20)}


def eichen(L: Lage, n0: int = ZUEGE, n1: int = 500, n2: int = 200, stufen=(0, 25, 50, 75, 100, 125, 150, 175), faelle=None) -> dict:
    null = {s: ziehe(L, n0, w, [SAAT, 1, w]) for s, w in STUECKE.items()}
    marke = {k: max(float(np.quantile(statistik(d)[k][:, KANDIDAT], 1 - GRENZE, method="higher")) for d in null.values()) for k in statistik(null["4 Wochen"])}
    out = dict(marke=marke, n0=n0, n1=n1, n2=n2, null={s: {k: dict(mitte=np.median(x, 0), q95=np.quantile(x, 1 - GRENZE, axis=0, method="higher")) for k, x in d.items()} for s, d in null.items()}, a={}, b={})
    print("95-%-Marken des Kandidaten:", {k: round(x, 4) for k, x in marke.items()}, flush=True)
    for m in stufen:
        s = statistik(ziehe(L, n1, 12, [SAAT, 2, m], mehr=m / 100))
        out["a"][str(m)] = {k: float((x[:, KANDIDAT] > marke[k]).mean()) for k, x in s.items()} | {"Vorsprung in der Mitte": float(np.median(s["ganze Zeit"][:, KANDIDAT]))}
        print(f"  (a) Mehrertrag {m} % im Jahr:", {k: round(x, 3) for k, x in out["a"][str(m)].items()}, flush=True)
    for i, (n, kw) in enumerate((FAELLE if faelle is None else faelle).items()):
        x = out["b"][n] = kette(L, n2, [SAAT, 3, i], marke, **kw)
        print(f"  {n}: Mehrertrag {[round(100 * q) for q in x['mehrertrag']]}, Vorsprung {({k: round(v, 3) for k, v in x['vorsprung'].items()})}\n      " + ", ".join(f"{k} {100 * v:.0f} %" for k, v in x["anteile"].items()), flush=True)
    return out


# ---------------------------------------------------------------------------
# Rechnen (erst nach der Anmeldung)
def zeilen(st, V, w, m: dict, kosten=KOSTEN, mit_zins: bool = False) -> list[dict]:
    """Je Markt alle Plätze: Zahlen in der Größe aus dem Namen und bei gleichem Rücksetzer. m: A halb mit denselben Kosten und demselben Zins."""
    kw = dict(kosten=kosten, mit_zins=mit_zins)
    n, x = zp.rechne(st, V, w, **kw), zp.gleicher_ruecksetzer(st, V, w, m["dd"], **kw)
    c = calmar(n["monat"], n["dd"])
    return [dict(monat=n["monat"][i], dd=n["dd"][i], calmar=c[i], gleich=x["monat"][i], lam=x["lam"][i], vorsprung=x["monat"][i] - m["monat"], umsatz_zwei=n["umsatz_zwei"][i],
                 verkaeufe=n["verkaeufe"][i]) for i in range(w.N)]


def andere_wege(L: Lage, zeit=LANG) -> tuple[list[str], Wege]:
    """Gold, S&P 500 und Geldmarkt im Platz: erst immer voll, dann nach derselben Regel wie A (Signal aus dem eigenen Kurs, beim S&P 500 aus dem Index)."""
    w = L.lang.korb.welt
    s, namen, on, idt, soll = rechner.zeitraum(w.tage, *zeit), [], [], [], []
    for n, rolle in ANDERE.items():
        k = w.rollen.index(rolle)
        a, v = sum(trend(w, k, m) for m in WIE_A.laengen) / len(WIE_A.laengen), np.nan_to_num(schwankung(w, k, WIE_A.fenster), nan=np.inf)
        for zusatz, x in (("", np.ones(w.T)), (", nach der Regel", a * np.minimum(1.0, WIE_A.ziel / np.maximum(v, 1e-9)))):
            namen, on, idt, soll = [*namen, n + zusatz], [*on, w.on[s, k]], [*idt, w.idt[s, k]], [*soll, x[s]]
    return namen, Wege(np.stack(on, 1), np.stack(idt, 1), np.stack(soll, 1)[:, :, None])


def anteil_im_konto(st, w, p: Platz) -> dict:
    """Wie viel Prozent des Kontos stecken nach dem Handel in der zweiten Anlage?"""
    b = zp.rechne(st, [p], w, buch=True)
    x = 100 * b["zwei_nach"][:, 0, 0] / b["konto9"][:, 0, 0]
    return dict(mittel=float(x.mean()), hoechstens=float(x.max()), dabei=float((x > 0).mean()), wenn_dabei=float(x[x > 0].mean()) if (x > 0).any() else 0.0)


def hauptrechnung(L: Lage, faelle=((1, False), (2, False), (1, True), (2, True))) -> dict:
    """Sechs Varianten und die einfachen Alternativen je Zeitraum. faelle: (normale oder doppelte Kosten, freies Geld mit 0 % oder mit Geldmarktzins)."""
    out, gross, echt = {}, [p for p in VARIANTEN if p.regel == 0], {f: Echt(L, gebuehr=f * bc.GEBUEHR) for f in (1, 2)}
    namen, andere = andere_wege(L)
    for name in (*ZEITEN, SEIT_2012):
        z, (st, w) = {}, echt[1][name]
        z["halten"], z["anteil"] = halten(st) | {"a_calmar": a_calmar(L, st)}, [anteil_im_konto(st, w, p) for p in VARIANTEN]
        # Bitcoin einfach halten, im Durchschnitt genauso viel wie bei der Regel: angeglichen beim selben Abstand in Punkten wie bei der Regel, daneben schon bei einem Zehntel des Anteils
        menge = [x["mittel"] / 100 for x in z["anteil"]]
        ruhig, oft = [Platz("halten", m, 0, schwelle=p.schwelle * p.platz / m) for m, p in zip(menge, VARIANTEN)], [Platz("halten", m) for m in menge]
        for f, zins in faelle:
            st, w = echt[f][name]
            k = (f * KOSTEN_A, f * KOSTEN[1])
            m, voll = zp.massstab(st, kosten=k, mit_zins=zins), zp.rechne(st, [A_VOLL], kosten=k, mit_zins=zins)
            r = {"mass": m, "bitcoin": zeilen(st, VARIANTEN, w, m, k, zins)[0]}
            r |= dict(zip(namen, zeilen(st, gross, andere.tage(rechner.zeitraum(L.lang.tage, st.von, st.bis)), m, (k[0], f * KOSTEN_ETF), zins)))
            for n, V in (("Bitcoin halten", ruhig), ("Bitcoin halten, oft angeglichen", oft)):
                r[n] = zeilen(st, V, Wege(w.on, w.idt, np.ones((st.T, 1, 1))), m, k, zins)[0]
            r["A voll"] = dict(monat=float(voll["monat"][0, 0]), dd=float(voll["dd"][0, 0]), calmar=float(calmar(voll["monat"], voll["dd"])[0, 0]))
            x = zp.gleicher_ruecksetzer(st, [NUR_A] * len(VARIANTEN), None, r["bitcoin"]["dd"], kosten=k, mit_zins=zins)          # A allein, so viel Einsatz, dass es genauso tief fällt
            r["A mit mehr Einsatz"] = dict(einsatz=x["lam"][0] / 2, monat=x["monat"][0])
            z[f"{f}|{'zins' if zins else '0'}"] = r
        out[name] = z
    return out


# ---------------------------------------------------------------------------
# Hauptzahl: Wie viel hängt nur am Kursanstieg?
def beste_tage(L: Lage, zahl: int = 20) -> np.ndarray:
    """Nummern der `zahl` besten Bitcoin-Tage 2013–2020 (22 bis 22 Uhr, montags mit dem Wochenende)."""
    z = bc._bereich(L.echt, *PRUEFEN)
    return np.sort(z.start + np.argsort(L.echt.schritte[z].sum(1))[-zahl:])


def abschlag(L: Lage) -> dict:
    """Bitcoin behält nur einen Teil seines Mehrertrags. Jeden Tag derselbe Abzug, das Soll wird aus den neuen Kursen neu gerechnet."""
    k, out = L.echt, {"anteile": {}, "logarithmus": {}, "je_haelfte": {}, "ohne": {}}
    ln = np.log1p(bc.anstieg(k, *PRUEFEN)) - np.log1p(L.zins_jahr)                        # Mehrertrag mit Zinseszins
    c = np.array([bc.abschlag_fuer_anteil(k, L.zins, *PRUEFEN, a) for a in ANTEILE] + [float(ln * (1 - a)) for a in ANTEILE])
    e, e2 = Echt(L, bc.abziehen(k, c)), Echt(L, bc.abziehen(k, c), 2 * bc.GEBUEHR)
    v = {"vorsprung": {n: e.vorsprung(n) for n in ZEITEN}, "mit_zins": {n: e.vorsprung(n, mit_zins=True) for n in ZEITEN},
         "doppelte_kosten": {n: e2.vorsprung(n, kosten=(2 * KOSTEN[0], 2 * KOSTEN[1])) for n in ZEITEN}}
    for i, (art, a) in enumerate([("anteile", a) for a in ANTEILE] + [("logarithmus", a) for a in ANTEILE]):
        out[art][str(a)] = dict(c=float(c[i]), zahlen={n: dict(mehrertrag=bc.mehrertrag(k, L.zins, *z, c[i]), anstieg=bc.anstieg(k, *z, c[i])) for n, z in ZEITEN.items()},
                                **{q: {n: x[i] for n, x in y.items()} for q, y in v.items()})
    for n in HAELFTEN:                                                                    # jede Hälfte für sich halbiert
        c = bc.abschlag_fuer_anteil(k, L.zins, *ZEITEN[n], 0.5)
        out["je_haelfte"][n] = dict(c=c, vorsprung=Echt(L, bc.abziehen(k, c)).vorsprung(n)[0])
    i, x = beste_tage(L), k.schritte.copy()
    x[i] = 0.0                                                                            # an diesen Tagen bewegt sich nichts
    e = Echt(L, x)
    out["ohne"]["ohne die 20 besten Tage"] = {n: e.vorsprung(n)[0] for n in ZEITEN}
    out["beste_tage"] = [dict(tag=str(daten.datum(k.tage[j]).date()), plus=float(np.exp(k.schritte[j].sum()) - 1)) for j in i]
    e = Echt(L)
    for n, (rest, von, bis) in OHNE.items():
        st, w = e.zeit(von, bis)
        out["ohne"][n] = {rest: zp.vorsprung(st, VARIANTEN, w)[0]}
    return out


def nullstelle(x: np.ndarray, y: np.ndarray) -> float:
    """x steigt. Ab welchem x bleibt y über null (dazwischen gerade Linie)? Liegt y nie unter null: -inf, liegt es am Ende noch darunter: inf."""
    i = np.flatnonzero(y <= 0)
    if not len(i):
        return float("-inf")
    i = i[-1]
    return float("inf") if i == len(x) - 1 else float(x[i] + (x[i + 1] - x[i]) * (0 - y[i]) / (y[i + 1] - y[i]))


def schwelle_im_jahr(L: Lage) -> dict:
    """Ab welchem Kursanstieg im Jahr lohnt sich der Platz? Echter Verlauf, jeden Tag gleich viel abgezogen."""
    ziel, out = np.concatenate([np.arange(-0.6, 0.6, 0.02), np.arange(0.6, 2.01, 0.1)]), {}
    for n, z in ZEITEN.items():
        x = bc.abziehen(L.echt, np.log1p(bc.anstieg(L.echt, *z)) - np.log1p(ziel))
        v = {k: Echt(L, x, f * bc.GEBUEHR).vorsprung(n, kosten=(f * KOSTEN[0], f * KOSTEN[1])) for k, f in (("normale Kosten", 1), ("doppelte Kosten", 2))}
        out[n] = dict(anstieg=ziel, vorsprung=v["normale Kosten"], ab={k: [nullstelle(ziel, y[:, i]) for i in range(len(VARIANTEN))] for k, y in v.items()})
    return out


def mit_gleichlauf(L: Lage, y: np.ndarray, rho: float) -> np.ndarray:
    """Jedem erfundenen Markt so viel Nasdaq beimischen, dass die Tagesrenditen mit rho zusammenlaufen, bei gleicher Schwankung. Die Bewegung des ETF über Nacht zählt zum
    Abend davor, die am Tag zum Tag."""
    st = L.st[GANZ]
    i = np.searchsorted(L.kalender.tage, st.tage)
    a, b, x = np.log(st.on), np.log(st.idt), np.zeros((len(L.kalender.tage), 3))
    x[i - 1, 2] = a - a.mean()
    x[i, 1] = b - b.mean()
    s, m = y[i[0]:].sum(1).std() / x[i[0]:].sum(1).std(), y[i[0]:].mean((0, 2))
    z = np.multiply(np.subtract(y, m[None, :, None]), (1 - rho ** 2) ** 0.5)
    z += (m + rho * s * x)[:, :, None]
    return z


def zufallswelten(L: Lage, n: int = 1000, gleichlauf=(0.0, 0.4), stufen=STUFEN, schwankung: float = 1.0) -> dict:
    """Dieselben Wochen neu gewürfelt, aber jeder Markt steigt im Jahr um genau so viel wie angegeben (0 = nach acht Jahren steht der Kurs, wo er angefangen hat).
    gleichlauf: Korrelation der Tagesrenditen mit dem Nasdaq-ETF. schwankung: 0,5 = jeder Schritt halb so groß. Zurück kommen Vorsprung und Folgen fürs Konto, je Variante."""
    out, st, mass = {}, L.st[GANZ], L.mass[GANZ]
    z, h = bc._bereich(L.kalender, *PRUEFEN), np.divide(L.kalender.stunden, bc.JAHR_H)[:, :, None]
    for rho in gleichlauf:
        for stueck, wochen in STUECKE.items():
            y = L.erfunden(n, wochen, np.random.default_rng([SAAT, 5, wochen]))
            y = np.multiply(mit_gleichlauf(L, y, rho) if rho else y, schwankung)
            eigen = y[z].sum((0, 1)) / float(h[z].sum())
            for g in stufen:
                w = L.wege_erfunden(np.subtract(y, np.multiply(h, eigen - np.log1p(g))))
                teile = [w.maerkte(np.arange(a, min(a + STAPEL, n))) for a in range(0, n, STAPEL)]
                v, b = np.concatenate([zp.vorsprung(st, VARIANTEN, x, mass) for x in teile]), [zp.rechne(st, VARIANTEN, x) for x in teile]
                m, dd = np.concatenate([x["monat"] for x in b]) - mass["monat"], np.concatenate([x["dd"] for x in b])
                out[f"{rho}|{stueck}|{g}"] = dict(mittel=v.mean(0), quantile=np.quantile(v, (0.05, 0.25, 0.5, 0.75, 0.95), axis=0), ueber_null=(v > 0).mean(0), name_mittel=m.mean(0),
                                                  name_quantile=np.quantile(m, (0.05, 0.5, 0.95), axis=0), dd=np.quantile(dd, (0.05, 0.5), axis=0), not_aus=(dd <= -10).mean(0))
            print(f"  Zufallswelten Gleichlauf {rho}, {stueck}: " + ", ".join(f"{100 * g:+.0f} %: {out[f'{rho}|{stueck}|{g}']['mittel'][KANDIDAT]:+.3f}" for g in stufen), flush=True)
    return out


# ---------------------------------------------------------------------------
# Die zwei Proben mit dem echten Bitcoin
def proben(L: Lage, n: int = ZUEGE) -> dict:
    e, drin = Echt(L), [p for p in VARIANTEN if p.regel == 0]
    echt = {k: e.vorsprung(k)[0] for k in ZEITEN}
    out = dict(n=n, echt=echt, a={}, b={}, b_nur_drittel={})
    for s, w in STUECKE.items():
        d = ziehe(L, n, w, [SAAT, 1, w])
        out["a"][s] = dict(p={k: [anteil(x[:, i], echt[k][i]) for i in range(len(VARIANTEN))] for k, x in d.items()}, mitte={k: np.median(x, 0) for k, x in d.items()},
                           q95={k: np.quantile(x, 1 - GRENZE, axis=0, method="higher") for k, x in d.items()},
                           schlechtere=[anteil(np.minimum(*(d[h][:, i] for h in HAELFTEN)), min(echt[h][i] for h in HAELFTEN)) for i in range(len(VARIANTEN))],
                           beste_von_sechs=anteil(d[GANZ].max(1), float(echt[GANZ].max())))
    # (b) jede mögliche Verschiebung: das ganze Soll, daneben nur die Drittel (die Bremse bleibt in echter Zeit)
    v = bc.schwankung(bc.verlauf(L.echt.schritte)[2])[:, 0]
    bremse = np.minimum(1.0, WIE_A.ziel / np.maximum(np.nan_to_num(v, nan=np.inf), 1e-9))
    falsch, falsch_d = {}, {}
    for h in HAELFTEN:
        st, w = e[h]
        falsch[h] = zur_falschen_zeit(st, w, VARIANTEN, L.mass[h])[0]
        nur = Wege(w.on, w.idt, w.soll[:, :, 1:2])
        falsch_d[h] = zur_falschen_zeit(st, nur, drin, L.mass[h], fest=bc.auf_handelstage(L.echt, st, bremse)[:, None])[0]
    for ziel, f, V in ((out["b"], falsch, VARIANTEN), (out["b_nur_drittel"], falsch_d, drin)):
        for i, p in enumerate(V):
            j = VARIANTEN.index(p)
            ziel[p.name] = p_verschoben({h: f[h][:, i] for h in HAELFTEN}, {h: float(echt[h][j]) for h in HAELFTEN}) | {
                "mitte": {h: float(np.median(f[h][:, i])) for h in HAELFTEN}, "q95": {h: float(np.quantile(f[h][:, i], 1 - GRENZE, method="higher")) for h in HAELFTEN}, "zahl": {h: len(f[h]) for h in HAELFTEN}}
    return out


# ---------------------------------------------------------------------------
# Pflichtangaben und Einzelheiten
def einbrueche(neun: np.ndarray, schluss: np.ndarray, grenze: float = 0.10) -> dict:
    """Wie oft liegt das Konto mindestens 10 % unter seinem Hoch? Abgelesen um 9 Uhr (vor dem Handel) und um 17:30. Gezählt wird bis zum nächsten neuen Hoch nur einmal."""
    e = np.stack([neun, schluss], 1).ravel()
    hoch = np.maximum.accumulate(np.concatenate([[1.0], e]))[1:]
    unten, zahl, frei = e / hoch - 1, 0, True
    for x, neu in zip(unten, e >= hoch):
        frei = frei or bool(neu)
        if frei and x <= -grenze:
            zahl, frei = zahl + 1, False
    return dict(zahl=zahl, tiefster=100 * float(unten.min()))


def verluste(st, b: dict, v: int) -> dict:
    """Größter Verlust durch Bitcoin in % des Kontos: an einem Tag (17:30 bis 17:30) und über ein Wochenende oder lange Feiertage (17:30 bis 9 Uhr, mindestens drei Tage)."""
    konto, zwei, zwei9, nach = (b[k][:, 0, v] for k in ("konto", "zwei", "zwei9", "zwei_nach"))
    nacht = 100 * (zwei9[1:] - zwei[:-1]) / konto[:-1]
    tag = nacht + 100 * (zwei[1:] - nach[1:]) / konto[:-1]
    lang = np.diff(st.tage) >= 3
    i, j = int(tag.argmin()), int(np.where(lang, nacht, np.inf).argmin())
    return dict(tag=float(tag[i]), tag_am=str(daten.datum(st.tage[i + 1]).date()), tag_bestes=float(tag.max()), wochenende=float(nacht[j]), wochenende_am=str(daten.datum(st.tage[j + 1]).date()))


def us_kalender(L: Lage) -> np.ndarray:
    """Das Soll je Werktag, wenn nur Tage der US-Börse zählen (an ihren Feiertagen gilt das alte Soll weiter)."""
    ln, us = bc.verlauf(L.echt.schritte)[2], np.isin(L.echt.tage, L.R["nasdaq"].tage)
    s, i = bc.soll(ln[us]), np.cumsum(us) - 1
    return np.where((i >= 0)[:, None, None], s[np.maximum(i, 0)], 0.0)


def startmonate(L: Lage, e: Echt, erster: str, letzter: str) -> dict:
    """Jeder Monat ist einmal der Anfang, das Ende ist immer Dezember 2020. Nur der Kandidat."""
    p, z = [VARIANTEN[KANDIDAT]], []
    for m in np.arange(np.datetime64(erster, "M"), np.datetime64(letzter, "M") + np.timedelta64(1, "M")):
        st, w = e.zeit(f"{m}-01", PRUEFEN[1])
        x, x2 = zp.rechne(st, p, w), zp.rechne(st, p, w, kosten=(2 * KOSTEN[0], 2 * KOSTEN[1]))
        h = halten(st)
        z.append([float(np.ravel(calmar(y["monat"], y["dd"]))[0]) for y in (x, x2, h)] + [a_calmar(L, st), float(zp.vorsprung(st, p, w)[0, 0])])
    z = np.array(z)
    return dict(zahl=len(z), halten=int((z[:, 0] > z[:, 2]).sum()), halten2=int((z[:, 1] > z[:, 2]).sum()), a_halten=int((z[:, 3] > z[:, 2]).sum()), calmar_a=int((z[:, 0] > z[:, 3]).sum()), gegen_a=int((z[:, 4] > 0).sum()),
                vorsprung=[float(z[:, 4].min()), float(np.median(z[:, 4])), float(z[:, 4].max())])


def einzelheiten(L: Lage, monate=("2012-07", "2018-01")) -> dict:
    e, out = Echt(L, regeln=REGELN), {}
    st, w = e[GANZ]
    g = gates(L, w)
    y = g["wert"]
    out["gates"] = [dict(name=p.name, **{k: bool(g[k][0, i]) for k in ("calmar", "dd", "jahre", "nachbarn", "kosten2", "trades", "alle")},
                         werte={k: float(y[k][0, i]) for k in ("monat", "dd", "calmar", "calmar2", "jahre_plus", "verkaeufe", "nachbar_min")}) for i, p in enumerate(VARIANTEN)]
    out["calmar_halten"], out["a_calmar"] = y["calmar_halten"], a_calmar(L)
    out["nachbarn"] = [dict(name=n, calmar=float(c[0])) for v, n, c in y["nachbarn"] if v == KANDIDAT]
    jahre, a = list(dict.fromkeys(daten.kalender(st.tage).year)), zp.rechne(st, [NUR_A], buch=True)
    ende = np.flatnonzero(np.concatenate([np.diff(daten.kalender(st.tage).year.to_numpy()) != 0, [True]]))
    aj = np.concatenate([[1.0], a["konto"][ende, 0, 0]])
    out["je_jahr"] = {str(j): [float(y["je_jahr"][n, 0, KANDIDAT]), float(100 * (aj[n + 1] / aj[n] - 1))] for n, j in enumerate(jahre)}
    out["not_aus"], out["verluste"], out["auftraege"] = {}, {}, {}
    for name in (GANZ, SEIT_2012):
        st, w = e[name]
        b = zp.rechne(st, [NUR_A, *VARIANTEN], w, buch=True)
        out["not_aus"][name] = {p.name: einbrueche(b["konto9"][:, 0, i], b["konto"][:, 0, i]) for i, p in enumerate([NUR_A, *VARIANTEN])}
        out["verluste"][name] = {p.name: verluste(st, b, i + 1) for i, p in enumerate(VARIANTEN)}
        out["auftraege"][name] = {p.name: float((np.abs(b["zwei_nach"][:, 0, i + 1] - b["zwei9"][:, 0, i + 1]) > 1e-12).sum() / st.jahre) for i, p in enumerate(VARIANTEN)}
    out["startmonate"] = startmonate(L, e, *monate)
    out["handelszeit"], us = {}, Echt(L, soll22=us_kalender(L))
    for n, art in (("9 Uhr (Regel)", None), ("17:30 desselben Tages", zp.zum_schluss), ("einen Handelstag später", zp.spaeter)):
        out["handelszeit"][n] = {k: zp.vorsprung(*((lambda s, q: (s, VARIANTEN, q))(*(e[k] if art is None else art(*e[k])))))[0] for k in ZEITEN}
    out["handelszeit"]["Signal nur an Tagen der US-Börse"] = {k: us.vorsprung(k)[0] for k in ZEITEN}
    # billigere und teurere ETPs: Jahresgebühr und Kosten je Rundreise
    out["gebuehr"] = {f"{g}|{k}": {n: Echt(L, gebuehr=g).vorsprung(n, kosten=(KOSTEN[0], k))[0] for n in ZEITEN} for g, k in ((0.15, 0.15), (0.15, 0.3), (1.0, 0.3), (2.0, 0.3), (1.0, 0.6), (2.0, 0.6))}
    # Gleichlauf der Wochenrenditen mit dem Nasdaq-ETF und mit A
    out["gleichlauf"] = {}
    for n in ZEITEN:
        st, w = e[n]
        b, x = np.cumprod(w.on[:, 0] * w.idt[:, 0]), {"Nasdaq": np.cumprod(st.on * st.idt), "A": zp.rechne(st, [A_VOLL], buch=True)["konto"][:, 0, 0]}
        i = np.arange(4, st.T, 5)
        out["gleichlauf"][n] = {k: float(np.corrcoef(np.diff(np.log(q[i])), np.diff(np.log(b[i])))[0, 1]) for k, q in x.items()}
    return out


# ---------------------------------------------------------------------------
def urteil(H: dict, B: dict, P: dict, E: dict) -> dict:
    """Die vorab angemeldeten Bedingungen für den Kandidaten. Nur wenn alle gelten, darf das Siegel auf. H: haupt, B: abschlag, P: proben, E: einzelheiten."""
    i, h = KANDIDAT, {n: H[n]["1|0"] for n in H}
    v, o = {n: h[n]["bitcoin"]["vorsprung"][i] for n in h}, B["ohne"]
    andere = {n: h[GANZ][n]["vorsprung"][i] for n in h[GANZ] if n not in ("mass", "bitcoin", "A voll", "A mit mehr Einsatz")}
    beste = max(andere, key=andere.get)
    b = {"in beiden Hälften besser als A": min(v[n] for n in HAELFTEN) > 0,
         "alle sechs Gates 2013–2020": E["gates"][i]["alle"],
         "höherer Calmar als A, 2013–2020 und seit Juni 2012": all(h[n]["bitcoin"]["calmar"][i] > H[n]["halten"]["a_calmar"] for n in (GANZ, SEIT_2012)),
         "Probe (a) höchstens 5 %, beide Stücklängen": all(x["p"][GANZ][i] <= GRENZE for x in P["a"].values()),
         "Probe (b) höchstens 5 %": P["b"][VARIANTEN[i].name]["beide"] <= GRENZE,
         "mit halbem Mehrertrag in beiden Hälften besser als A": min(B["anteile"]["0.5"]["vorsprung"][n][i] for n in HAELFTEN) > 0,
         "ohne die 20 besten Tage, ohne 2013 und ohne 2017 noch besser als A": min(*(o["ohne die 20 besten Tage"][n][i] for n in HAELFTEN), *(o[n][rest][i] for n, (rest, _, _) in OHNE.items())) > 0,
         "2013–2020 besser als jede einfache Alternative im selben Platz": v[GANZ] > andere[beste]}
    return dict(bedingungen={k: bool(x) for k, x in b.items()}, vorsprung=v, beste_alternative=[beste, andere[beste]], siegel_auf=all(b.values()))


def angemeldet(pfad: Path = PROTOKOLL) -> bool:
    """Steht die Familie schon im Suchprotokoll? Vorher wird keine Taktik gerechnet."""
    with pfad.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritt = ((argv if argv is not None else sys.argv[1:]) or ["text"])[0]
    if schritt not in ("eichen", "rechnen", "probe", "welten", "text", "alles"):
        raise SystemExit(__doc__)
    t0 = time.time()

    def sichern(name, d):
        d = schlicht(d)
        protokoll.speichere(FAMILIE, name, d)
        print(f"{name}: fertig ({time.time() - t0:.0f} s)", flush=True)
        return d
    if schritt != "eichen" and not angemeldet():
        raise SystemExit(f"„{IM_PROTOKOLL}“ steht noch nicht in suchprotokoll.csv. Erst anmelden, dann rechnen.")
    L = None if schritt == "text" else Lage(daten.reihen())
    if schritt in ("eichen", "alles"):
        sichern("eichung", eichen(L))
    if schritt in ("rechnen", "alles"):
        sichern("haupt", hauptrechnung(L))
        sichern("abschlag", abschlag(L))
        sichern("schwelle", schwelle_im_jahr(L))
        sichern("einzelheiten", einzelheiten(L))
    if schritt in ("probe", "alles"):
        sichern("proben", proben(L))
    if schritt in ("welten", "alles"):
        sichern("welten", zufallswelten(L))
        sichern("welten_ruhig", zufallswelten(L, schwankung=0.5))                       # nachträglich ergänzt, nur Bericht
    if schritt in ("text", "alles"):
        from sim.suche.runde8_text import text
        print(text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
