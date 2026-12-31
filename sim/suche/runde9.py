"""Suche 9: Wird Kandidat A besser, wenn er die Schwankung genauer misst? (Bericht: gemeinsam/wissen/taktik-suche-9.md, Rechenteile: messung.py)

  python -m sim.suche.runde9 daten        VXN holen, Hoch und Tief prüfen
  python -m sim.suche.runde9 vorhersage   wie gut sagt jede Messung die nächsten Tage voraus? Wahl auf „Lernen“, Bestätigung auf „Prüfen“
  python -m sim.suche.runde9 gewinn       die gewählte Messung in A: gegen A, Gates, Nachbarn, Startmonate, andere Märkte
  python -m sim.suche.runde9 probe        dieselbe Korrektur zur falschen Zeit, und findet diese Probe überhaupt etwas?  [--prozesse 3]
  python -m sim.suche.runde9 neben        Nebenfragen: alle Messungen in A, geschenkte Zukunft, anderes Fehlermaß, warum das Ergebnis so ist
  python -m sim.suche.runde9 text         alle Tabellen als Markdown (rechnet nichts)
  python -m sim.suche.runde9 alles        alles nacheinander, rund sechs Minuten

Reihenfolge fest eingebaut: Ohne Anmeldung rechnet nichts, und der Gewinn kommt erst dran, wenn die Wahl gespeichert ist.
Alles bis 2020-12-31, das Siegel bleibt dabei zu.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from sim.suche import daten, messung as ms, protokoll, pruefung, rechner, vergleich, welten
from sim.suche.bausteine import gewichte, kurz, schwelle
from sim.suche.daten import datum, tag
from sim.suche.familien.trend_schwankung import RAUM
from sim.suche.mutation import nachbarn as schritte
from sim.suche.vergleich import A
from sim.suche.welten import Korb

FAMILIE = "messung"
IM_PROTOKOLL = "Messung der Schwankung"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
LERNEN = ("1900-01-01", ms.LERNEN_BIS)
PRUEFEN = ("2013-01-01", "2020-12-31")
USA = ["sp500", "nasdaq"]
ECHT, LANG = "etf", "lang"       # die zwei Zeiträume, die entscheiden: SXRV.DE 2013–2020 und der Nasdaq in Euro nachgebaut, vom ersten Tag der Messung bis 2020


def angemeldet(pfad: Path = PROTOKOLL) -> bool:
    """Steht die Familie im Suchprotokoll? Ohne Anmeldung rechnet dieses Programm nichts."""
    with pfad.open(encoding="utf-8-sig", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def schlicht(x):
    """Für JSON: Schlüssel als Text, numpy-Werte als gewöhnliche Zahlen, Verläufe (Schlüssel mit _) weg."""
    if isinstance(x, dict):
        return {" ".join(map(str, k)) if isinstance(k, tuple) else str(k): schlicht(v) for k, v in x.items() if not str(k).startswith("_")}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [schlicht(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    return x


# ---------------------------------------------------------------------------
# Schritt 2: Vorhersage
def tabelle(messer: ms.Messer, maerkte: list[str], arten: list[str], von, bis, mass=ms.quadrat) -> dict:
    """Weg zur Zukunft und typischer Fehler je Messung, je Zelle (Markt, Zeitraum) und im Mittel. S20 steht immer vorn."""
    q = ms.fehlerquadrate(messer, maerkte, arten, von, bis, mass)
    w = ms.weg(q, wurzel=mass is ms.quadrat)
    return dict(arten=arten, weg=np.mean(list(w.values()), axis=0), typisch=np.mean([np.sqrt(e.mean(axis=0)) for _, e in q.values()], axis=0),
                je_zelle=w, tage={k: len(t) for k, (t, _) in q.items()}, von={k: str(datum(t[0]).date()) for k, (t, _) in q.items()}, _q=q)


def waehlen(messer: ms.Messer, mass=ms.quadrat) -> dict:
    """Die Wahl auf „Lernen“, genau nach der Anmeldung: erst die Kurs-Messungen auf neun Märkten, dann die Optionen in den USA."""
    preise = tabelle(messer, ms.NAMEN, ms.KURS, *LERNEN, mass)
    i = ms.waehle(preise["weg"][1:])
    if i is None:
        return dict(kurs=preise, optionen=None, sieger=None, option=None, option_besser_in=None, ersetzt=False, wahl=None)
    sieger = ms.KURS[1 + i]
    opt = tabelle(messer, USA, ["S20", sieger, *ms.OPTIONEN], *LERNEN, mass)
    j = ms.waehle(opt["weg"][2:])
    vier = None if j is None else sum(bool(w[2 + j] > w[1]) for w in opt["je_zelle"].values())
    ersetzt = j is not None and vier == len(opt["je_zelle"]) and opt["weg"][1] < 0.9 * opt["weg"][2 + j]
    return dict(kurs=preise, optionen=opt, sieger=sieger, option=None if j is None else ms.OPTIONEN[j], option_besser_in=vier, ersetzt=bool(ersetzt), wahl=ms.OPTIONEN[j] if ersetzt else sieger)


def bestaetigen(messer: ms.Messer, wahl: str) -> dict:
    """Einmal auf „Prüfen“, nur die gewählte Messung gegen A."""
    mit_v = wahl in ms.OPTIONEN
    arten = ["S20", wahl] if mit_v else ms.KURS
    t = tabelle(messer, USA if mit_v else ms.NAMEN, arten, *PRUEFEN)
    k = arten.index(wahl)
    s = {n: ms.sicherheit(t["_q"], k, stueck=n) for n in (60, 120)}
    return dict(wahl=wahl, weg=t["weg"][k], typisch=t["typisch"][k], typisch_a=t["typisch"][0], je_zelle={c: w[k] for c, w in t["je_zelle"].items()}, tage=t["tage"], sicherheit=s,
                bestaetigt=s[60]["ueber_null"] >= 0.95)


# ---------------------------------------------------------------------------
# Schritt 3: Gewinn. Die neue Messung in A, sonst alles gleich
def taktik(art: str, k: float) -> dict:
    """Kandidat A, nur mit der Messung `art` mal k statt der Standardabweichung aus 20 Tagen."""
    return {"trend": dict(A["trend"]), "messung": {"art": art, "faktor": k, "ziel": A["schwankung"]["ziel"]}, "schwelle": dict(A["schwelle"])}


def faktor(messer: ms.Messer, art: str, markt: str = "nasdaq") -> float:
    """Fester Faktor k aus Daten bis Ende 2012, auf vier Stellen gerundet."""
    return round(ms.gleicher_einsatz(messer.markt[markt], messer.sigma(markt, art), messer.sigma(markt, "S20")), 4)


def nachbarn(messer: ms.Messer, x: dict) -> list[dict]:
    """Die acht Nachbarn aus der Anmeldung. Durchschnitte, Ziel und Schwelle auf den Leitern von Familie A, jede Nachbar-Messung mit eigenem k."""
    p = x["messung"]
    r = {"trend": {"laengen": RAUM["trend"]["laengen"]}, "messung": {"ziel": RAUM["schwankung"]["ziel"]}, "schwelle": {"punkte": RAUM["schwelle"]["punkte"]}}
    return schritte(x, r) + [{**x, "messung": {**p, "art": a, "faktor": faktor(messer, a)}} for a in ms.nachbar_messungen(p["art"])]


def familie(messer: ms.Messer) -> SimpleNamespace:
    """Was pruefung.gates von einer Familie braucht."""
    return SimpleNamespace(name=FAMILIE, kosten=rechner.KOSTEN, halten_alle=False, mischung=False, min_trades=30, nachbarn=lambda x: nachbarn(messer, x))


def erster_tag(korb: Korb, messer: ms.Messer, art: str):
    """Erster Handelstag, an dem die Messung bekannt ist und die Durchschnitte ihre Vorgeschichte haben."""
    w, k = korb.welt, korb.kern
    da = np.isfinite(ms.bekannt(korb, k, messer.sigma(w.rollen[k], art))) & (np.arange(w.T) >= max(w.start, 1))
    return datum(w.tage[int(np.argmax(da))])


def orte(messer: ms.Messer, *arten: str) -> dict:
    """Name -> (Korb, von, bis) für die zwei Zeiträume, die entscheiden. Der lange beginnt, wenn alle `arten` da sind."""
    if "orte" not in messer._merk:
        nachbau = Korb(welten.anleger_de(messer.R), ohne=("sp500", "dax", "gold", "anleihen"))        # Nasdaq in Euro aus Indexkursen, freies Geld bar
        messer._merk["orte"] = [ms.anheften(x, messer) for x in (welten.handel_einzeln(messer.R, "nasdaq"), nachbau)]
    etf, lang = messer._merk["orte"]
    return {ECHT: (etf, *PRUEFEN), LANG: (lang, max(erster_tag(lang, messer, a) for a in arten), PRUEFEN[1])}


def zahlen(E: np.ndarray, jahre: float) -> dict:
    """Kontoverläufe (Tage, Fassungen) -> Ø Monat und größter Rücksetzer in %, Calmar. Gerechnet wie in rechner.kennzahlen."""
    e = np.concatenate([np.ones((1, E.shape[1])), E])
    dd = np.min(np.divide(e, np.maximum.accumulate(e, axis=0)), axis=0) - 1
    jahr = e[-1] ** (1 / jahre) - 1
    return dict(monat=100 * ((1 + jahr) ** (1 / 12) - 1), dd=100 * dd, calmar=np.divide(jahr, np.maximum(np.negative(dd), 1e-9)))


def viele(korb: Korb, X: np.ndarray, von, bis, h, kosten: float = rechner.KOSTEN) -> dict:
    """Viele Fassungen auf einmal. X: Anteil der Kern-Anlage (alle Tage der Welt, Fassungen). h: Schwelle, eine Zahl oder je Fassung eine."""
    w, k = korb.welt, korb.kern
    s = rechner.zeitraum(w.tage, von, bis)
    X = pruefung._erste_zeile(X[:s.stop], s.start)
    return zahlen(rechner.lauf(w.on[s][:, None, [k]], w.idt[s][:, None, [k]], X[:, None, :, None], h, kosten)[0][:, 0], (w.tage[s.stop - 1] - w.tage[s.start]) / 365.25)


def gleicher_ruecksetzer(W: np.ndarray, korb: Korb, von, bis, h: float, ziel: float, hoechstens: float = 1.0) -> dict:
    """Depot so groß gestellt, dass der größte Rücksetzer `ziel` (negativ, in %) gerade noch hält, höchstens das `hoechstens`-Fache. Monat dabei.
    Drei Runden mit je 40 Größen, die letzte vor dem ersten Verstoß zählt."""
    lo, hi, monat = 0.0, hoechstens, 0.0
    for _ in range(3):
        groessen = lo + (hi - lo) * np.arange(1, 41) / 40
        x = viele(korb, np.multiply(W[:, [korb.kern]], groessen), von, bis, h * groessen)
        zu_viel = x["dd"] < ziel
        if not zu_viel.any():
            return dict(groesse=float(hi), monat=float(x["monat"][-1]))
        i = int(np.argmax(zu_viel))
        lo, hi, monat = (lo, groessen[0], monat) if i == 0 else (groessen[i - 1], groessen[i], x["monat"][i - 1])
    return dict(groesse=float(lo), monat=float(monat))


KURZ = ("monat", "jahr", "dd", "calmar", "sharpe", "schwankung", "jahre_plus", "verkaeufe", "umsatz_jahr", "je_jahr")


def _k(k: dict) -> dict:
    return {n: k[n] for n in KURZ if n in k}


def gegen_a(x: dict, korb: Korb, von, bis) -> dict:
    """Die neue Fassung, A und Halten in derselben Welt über dieselben Tage. `gleich`: bei dem Rücksetzer, den A mit halbem Einsatz hat."""
    out, W = {}, {"neu": (gewichte(x, korb), schwelle(x)), "a": (gewichte(A, korb), schwelle(A)), "halten": (pruefung.fest(korb, [korb.kern]), 0.0)}
    ziel = float(viele(korb, 0.5 * W["a"][0][:, [korb.kern]], von, bis, 0.5 * schwelle(A))["dd"][0])
    for n, (w, h) in W.items():
        out[n] = _k(pruefung.konto(w, korb, von, bis, h)) | dict(calmar_doppelt=pruefung._calmar(pruefung.konto(w, korb, von, bis, h, 2 * rechner.KOSTEN)),
                                                                 gleich=gleicher_ruecksetzer(w, korb, von, bis, h, ziel))
    s = rechner.zeitraum(korb.welt.tage, von, bis)
    a, b = W["neu"][0][s, korb.kern], W["a"][0][s, korb.kern]
    return out | dict(von=str(datum(korb.welt.tage[s.start]).date()), bis=str(datum(korb.welt.tage[s.stop - 1]).date()), ziel=ziel, einsatz=float(a.mean()), einsatz_a=float(b.mean()),
                      abstand=float(np.abs(a - b).mean()), tage_ab_10=float((np.abs(a - b) >= 0.10).mean()),
                      besser=out["neu"]["calmar"] > out["a"]["calmar"], besser_doppelt=out["neu"]["calmar_doppelt"] > out["a"]["calmar_doppelt"])


def startmonate(x: dict, korb: Korb) -> dict:
    n, a = (vergleich.startmonate(korb, y, "2011-01", "2018-01", PRUEFEN[1]) for y in (x, A))
    m = n["je_start"]
    return dict(zahl=n["zahl"], gate=n["gate"], gate_doppelt=n["gate_doppelte_kosten"], gate_a=a["gate"], gate_a_doppelt=a["gate_doppelte_kosten"],
                gegen_a=sum(m[i][0] > a["je_start"][i][0] for i in m), gegen_a_doppelt=sum(m[i][1] > a["je_start"][i][1] for i in m))


ABSTUERZE = [("2000–03", "2001-03-01", "2003-03-31"), ("2008", "2007-10-01", "2009-03-31"), ("2020", "2020-02-01", "2020-04-30")]


def einzelheiten(messer: ms.Messer, art: str) -> dict:
    """Alles über eine Messung in A: die zwei Zeiträume, Gates, Nachbarn, Startmonate, Handelszeit, Sicherheit des Vorsprungs."""
    x, zz = taktik(art, faktor(messer, art)), orte(messer, art)
    etf, von, bis = zz[ECHT]
    korb, ab, _ = zz[LANG]
    out = dict(taktik=x, zeiten={n: gegen_a(x, *o) for n, o in zz.items()}, gates=pruefung.gates(familie(messer), x, etf, von, bis), startmonate=startmonate(x, etf),
               nachbarn_lang=[dict(kurz=kurz(n), calmar=pruefung._calmar(pruefung.konto(gewichte(n, korb), korb, ab, bis, schwelle(n)))) for n in nachbarn(messer, x)],
               handelszeit={w: {n: _k(k) for n, k in vergleich.handelszeit(gewichte(y, etf), etf, von, bis, schwelle(y)).items()} for w, y in (("neu", x), ("a", A))},
               auftraege={w: vergleich.auftraege(gewichte(y, etf), etf, von, bis, schwelle(y))["je_jahr"] for w, y in (("neu", x), ("a", A))}, sicher={}, abstuerze=[])
    for n, (korb, a, b) in zz.items():
        k = {w: pruefung.konto(gewichte(y, korb), korb, a, b, schwelle(y)) for w, y in (("taktik", x), ("a", A))}
        out["sicher"][n] = pruefung.vorsprung({w: pruefung.monatsstaende(v) for w, v in k.items()}, "a")
        if n == LANG:
            out["abstuerze"] = [dict(name=name, neu=vergleich.im_abschnitt(k["taktik"], c, d), a=vergleich.im_abschnitt(k["a"], c, d)) for name, c, d in ABSTUERZE]
    return out


def andere_maerkte(messer: ms.Messer, art: str) -> dict:
    """Dieselbe Regel in den anderen Märkten, jeder mit eigenem k: vom ersten Tag der Messung bis 2012, 2013 bis 2020 und alles zusammen."""
    out = {}
    for korb in welten.maerkte(messer.R):
        n = korb.welt.rollen[korb.kern]
        if n == "nasdaq" or not np.isfinite(messer.sigma(n, art)).any():
            continue
        ms.anheften(korb, messer)
        x, ab = taktik(art, faktor(messer, art, n)), erster_tag(korb, messer, art)
        out[n] = dict(k=x["messung"]["faktor"], **{z: gegen_a(x, korb, *o) for z, o in (("bis_2012", (ab, LERNEN[1])), ("ab_2013", PRUEFEN), ("lang", (ab, PRUEFEN[1])))})
    korb = ms.anheften(welten.handel_einzeln(messer.R, "sp500"), messer)
    out["SXR8.DE"] = dict(k=out["sp500"]["k"], ab_2013=gegen_a(taktik(art, out["sp500"]["k"]), korb, *PRUEFEN))
    return out


def bedingungen(best: dict, e: dict, probe: dict, taugt: bool) -> dict:
    """Alle Bedingungen fürs Siegel aus der Anmeldung. Die Gewinn-Probe zählt nur, wenn sie erfundene gute Messungen findet."""
    zz = e["zeiten"].values()
    b = dict(vorhersage=bool(best["bestaetigt"]), gates=bool(e["gates"]["bestanden"]), besser=all(z["besser"] for z in zz), besser_doppelt=all(z["besser_doppelt"] for z in zz),
             probe=probe["probe"]["p"] <= 0.05 or not taugt)
    return b | dict(alle=all(b.values()))


# ---------------------------------------------------------------------------
# Gewinn-Probe: dieselbe Korrektur zur falschen Zeit
JAHR, SAAT, ZUEGE, ERFUNDEN = 252, 9, 1000, 200
BLIND = "ein Viertel, blind an Absturz-Tagen"                            # nachträglich dazu, nicht angemeldet: Eine echte Messung sieht den Absturz nicht kommen
STUFEN = ("ohne Können", "so gut wie unsere", 0.10, 0.25, 0.50, BLIND)   # erfundene Messungen für die Eichung: Weg zur Zukunft
REIN = (0.10, 0.25, 0.50, 1.0)                                           # dasselbe ohne jeden Irrtum: Dieser Anteil der Zukunft ist einfach bekannt
SPRUNG = np.log(1.5)             # Absturz-Tag: Die Bremse greift, und die nächsten 20 Tage schwanken mehr als anderthalbmal so stark wie die letzten 20


def bremse_greift(messer: ms.Messer) -> tuple[np.ndarray, np.ndarray]:
    """Nasdaq, je Tag: Greift die Bremse von A (Trend an, S20 über dem Ziel)? Und d = ln(nächste 20 Tage / S20), null, wo die Zukunft fehlt."""
    m, S = messer.markt["nasdaq"], messer.sigma("nasdaq", "S20")
    d = np.log(m.ziel(20)) - np.log(S)
    return (m.trend() > 0) & (S > A["schwankung"]["ziel"]), np.where(np.isfinite(d), d, 0.0)


class Falschzeit:
    """A mit korrigierter Bremse: s = S20 x exp(lnq). lnq gilt je Signaltag eines Marktes ab `ab` (Zeile auf seinem Kalender).
    Rechnet die zwei Zeiträume für viele Verschiebungen von lnq auf einmal. Ergebnis: Calmar geteilt durch den von A."""

    def __init__(self, messer: ms.Messer, markt: str, zeitorte: list, ab: int):
        self.ab, self.n, self.orte = ab, len(messer.markt[markt].tage) - ab, []
        lna = np.log(messer.sigma(markt, "S20"))
        for korb, von, bis in zeitorte:
            w, k = korb.welt, korb.kern
            s = rechner.zeitraum(w.tage, von, bis)
            zeile = w.sig[k][1][s]
            if zeile[0] < ab:
                raise ValueError("Zeitraum beginnt vor der Messung")
            o = SimpleNamespace(on=w.on[s][:, None, [k]], idt=w.idt[s][:, None, [k]], trend=pruefung.h1_gewichte(korb)[s, k], lna=lna[zeile], zeile=zeile - ab,
                                jahre=(w.tage[s.stop - 1] - w.tage[s.start]) / 365.25)
            o.a = float(self._calmar(o, np.zeros((len(zeile), 1)))[0])
            self.orte.append(o)

    def _calmar(self, o, lnq: np.ndarray) -> np.ndarray:
        s = np.exp(np.add(o.lna[:, None], lnq))
        W = np.multiply(o.trend[:, None], np.minimum(1.0, np.divide(float(A["schwankung"]["ziel"]), s)))
        return zahlen(rechner.lauf(o.on, o.idt, W[:, None, :, None], schwelle(A))[0][:, 0], o.jahre)["calmar"]

    def verhaeltnis(self, lnq: np.ndarray, versatz=(0,)) -> np.ndarray:
        """(Verschiebungen, 2). lnq: ein Wert je Signaltag ab `ab`. versatz 0 = echt."""
        v, out = np.asarray(versatz), []
        for teil in (v[i:i + 1000] for i in range(0, len(v), 1000)):                # in Stücken, sonst braucht es zu viel Speicher
            c = [self._calmar(o, lnq[np.mod(np.subtract(o.zeile[:, None], teil[None, :]), self.n)]) for o in self.orte]
            out.append(np.stack([1 + (x - o.a) / abs(o.a) for x, o in zip(c, self.orte)], axis=1))
        return np.concatenate(out)

    def ziehe(self, rng, zahl: int) -> np.ndarray:
        """Verschiebungen um mindestens ein Jahr, auch von hinten gesehen."""
        return rng.integers(JAHR, self.n - JAHR + 1, zahl)

    def probe(self, lnq: np.ndarray, versatz: np.ndarray) -> dict:
        """Anteil der Verschiebungen, die im schlechteren Zeitraum mindestens so gut sind. `a_unveraendert`: was A selbst in dieser Probe bekäme."""
        echt, z = self.verhaeltnis(lnq)[0], self.verhaeltnis(lnq, versatz)
        anteil = lambda x, grenze: float((1 + (x >= grenze).sum()) / (1 + len(x)))
        return dict(echt=echt, p=anteil(z.min(axis=1), echt.min()), p_je=[anteil(z[:, i], echt[i]) for i in (0, 1)], mitte=np.median(z, axis=0), a_unveraendert=anteil(z.min(axis=1), 1.0), zahl=len(z))


def zutaten(messer: ms.Messer, art: str, k: float) -> dict:
    """Nasdaq ab dem ersten Tag der Messung: lnq = ln(k x neu / alt), d = ln(nächste 20 Tage / alt), lnq = c + b x d + Rest. b = so viel von der Zukunft
    steckt in der Korrektur, Rest = Irrtum. Die letzten 20 Tage kennen ihre Zukunft nicht, dort ist d null. `absturz`: welche Tage Absturz-Tage sind."""
    neu, alt, z = np.log(k * messer.sigma("nasdaq", art)), np.log(messer.sigma("nasdaq", "S20")), np.log(messer.markt["nasdaq"].ziel(20))
    ab = int(np.argmax(np.isfinite(neu) & np.isfinite(alt)))
    q, d = neu[ab:] - alt[ab:], z[ab:] - alt[ab:]
    da = np.isfinite(d)
    b, c = np.polyfit(d[da], q[da], 1)
    rest = q - c - b * np.where(da, d, d[da].mean())
    an, sprung = bremse_greift(messer)
    return dict(ab=ab, lnq=q, d=np.where(da, d - d[da].mean(), 0.0), rest=rest - rest.mean(), b=float(b), var_d=float(d[da].var()), var_rest=float(rest[da].var()),
                absturz=(an & (sprung > SPRUNG))[ab:])


def erfinde(u: dict, stufe, versatz: int) -> np.ndarray:
    """lnq einer erfundenen Messung: Anteil a der Zukunft richtig, dazu die Irrtümer der echten Messung an anderer Stelle. `stufe` = Weg zur Zukunft.
    Der Fehler hat dann die Varianz (1 - a)² var(d) + var(Rest), daraus folgt a. Reicht das nicht (sehr guter Weg), schrumpfen die Irrtümer."""
    v, faktor_rest, d = u["var_rest"] / u["var_d"], 1.0, u["d"]
    if stufe == BLIND:
        stufe, d = 0.25, np.where(u["absturz"], 0.0, d)
    if isinstance(stufe, str):
        a = {"ohne Können": 0.0, "so gut wie unsere": u["b"]}[stufe]
    else:
        frei = (1 - stufe) ** 2 - v
        a, faktor_rest = (1 - np.sqrt(frei), 1.0) if frei >= 0 else (1.0, (1 - stufe) / np.sqrt(v))
    return a * d + faktor_rest * np.roll(u["rest"], versatz)


def gewinn_probe(messer: ms.Messer, art: str, zahl: int = ZUEGE) -> dict:
    """Die registrierte Probe (`probe`, dazu `alle` = mit jeder möglichen Verschiebung) und daneben die leichte Fassung aus Suche 3: die ganze Messung
    verschoben, nicht nur die Korrektur. `rein`: dieselbe Probe für einfach geschenkte Zukunft."""
    k = faktor(messer, art)
    u = zutaten(messer, art, k)
    f, leicht = (Falschzeit(messer, "nasdaq", list(orte(messer, art).values()), u["ab"]) for _ in range(2))
    ziehe = lambda nr: f.ziehe(np.random.default_rng([SAAT, nr]), zahl)
    for o in leicht.orte:                                                      # Bremse nur aus der verschobenen Messung: S20 fällt heraus
        o.lna = np.zeros_like(o.lna)
    return dict(art=art, k=k, tage=f.n, b=u["b"], var_rest_je_d=u["var_rest"] / u["var_d"], probe=f.probe(u["lnq"], ziehe(1)), alle=f.probe(u["lnq"], np.arange(JAHR, f.n - JAHR + 1)),
                leicht=leicht.probe(np.log(messer.sigma("nasdaq", "S20"))[u["ab"]:] + u["lnq"], ziehe(2)), rein={str(a): f.probe(a * u["d"], ziehe(4)) for a in REIN})


_P: dict = {}


def _eich_vorbereiten(art: str, messer: ms.Messer | None = None):
    m = messer or ms.Messer(daten.reihen())
    u = zutaten(m, art, faktor(m, art))
    _P[art] = u, Falschzeit(m, "nasdaq", list(orte(m, art).values()), u["ab"])


def _eich_lauf(auftrag) -> tuple:
    art, i, stufe, nr, zahl = auftrag
    u, f = _P[art]
    rng = np.random.default_rng([SAAT, 3, i, nr])
    r = f.probe(erfinde(u, stufe, int(f.ziehe(rng, 1)[0])), f.ziehe(rng, zahl))
    return i, r["p"], *r["echt"]


def eichen(messer: ms.Messer, art: str, erfunden: int = ERFUNDEN, zahl: int = ZUEGE, prozesse: int = 3) -> dict:
    """Wie oft besteht eine erfundene Messung mit bekanntem Können die Gewinn-Probe?"""
    auftraege = [(art, i, s, nr, zahl) for i, s in enumerate(STUFEN) for nr in range(erfunden)]
    if prozesse > 1:
        with Pool(prozesse, _eich_vorbereiten, (art,)) as pool:
            x = np.array(pool.map(_eich_lauf, auftraege, chunksize=10))
    else:
        _eich_vorbereiten(art, messer)
        x = np.array([_eich_lauf(a) for a in auftraege])
    out = {}
    for i, s in enumerate(STUFEN):
        y = x[x[:, 0] == i, 1:]
        out[str(s)] = dict(bestanden=float((y[:, 0] <= 0.05).mean()), besser_in_beiden=float((y[:, 1:].min(axis=1) > 1).mean()), mitte=np.median(y[:, 1:], axis=0))
    return dict(art=art, erfunden=erfunden, zahl=zahl, stufen=out, taugt=out["0.25"]["bestanden"] >= 0.80)


# ---------------------------------------------------------------------------
# Nebenfragen, entscheiden nichts
ANTEILE = (0.05, 0.10, 0.25, 0.50, 1.0)


def geschenkt(messer: ms.Messer) -> dict:
    """Die Vorprobe: Was verdient A, wenn ihm ein Teil der Zukunft geschenkt wird? s = S20 hoch (1 - Anteil) mal (nächste 20 Tage) hoch Anteil. Orte: der ETF
    2013–2020 und neun Märkte ab dem Tag, an dem ihre Durchschnitte da sind. Je Ort: Calmar, Sharpe, Monat bei 15 % Rücksetzer (dafür auch über 100 %)."""
    out, ziel = {}, float(A["schwankung"]["ziel"])
    for ort, korb, von in [(ECHT, orte(messer, "S20")[ECHT][0], PRUEFEN[0])] + [(k.welt.rollen[k.kern], k, datum(k.welt.tage[k.welt.start])) for k in welten.maerkte(messer.R)]:
        n = korb.welt.rollen[korb.kern]
        m, a = messer.markt[n], messer.sigma(n, "S20")
        fassungen = {"A": a, **{f"{100 * q:.0f} %": np.exp((1 - q) * np.log(a) + q * np.log(m.ziel(20))) for q in ANTEILE}, "nächste 5 Tage": m.ziel(5)}
        for name, s in fassungen.items():
            W = pruefung.h1_gewichte(korb)
            W[:, korb.kern] *= ms.bremse(ms.bekannt(korb, korb.kern, s), ziel)
            k = pruefung.konto(W, korb, von, PRUEFEN[1], schwelle(A))
            out.setdefault(name, {})[ort] = [k["calmar"], k["sharpe"], gleicher_ruecksetzer(W, korb, von, PRUEFEN[1], schwelle(A), -15.0, hoechstens=4.0)["monat"]]
    return {name: dict(orte=x, mittel=np.mean(list(x.values()), axis=0)) for name, x in out.items()}


def im_corona_absturz(tage: np.ndarray) -> np.ndarray:
    """Februar bis April 2020: In diese Zeit fällt der größte Rücksetzer von A seit 2013, an ihm hängt der Calmar beim ETF."""
    _, von, bis = ABSTUERZE[-1]
    return (tage >= tag(von)) & (tage <= tag(bis))


def rang(x) -> np.ndarray:
    """Platz jedes Werts, der kleinste bekommt 0."""
    return np.argsort(np.argsort(np.asarray(x), kind="stable"), kind="stable")


def gleichlauf(x, y) -> float:
    """Gleichlauf zweier Rangfolgen: 1 = dieselbe Reihenfolge, 0 = kein Zusammenhang, -1 = genau umgekehrt."""
    return float(np.corrcoef(rang(x), rang(y))[0, 1])


def alle_messungen(messer: ms.Messer, zahl: int = ZUEGE) -> dict:
    """Jede der 22 Messungen in A, mit eigenem k je Markt, immer über dieselben Tage: die zwei Zeiträume, die entscheiden (der lange beginnt, wenn die letzte
    Messung da ist), samt Gewinn-Probe. Dazu die Kurs-Messungen in neun Märkten, die mit Optionen in den USA. S20 ist A.
    Woran hängt der Calmar? `gleichlauf_weg`: an der Vorhersage im selben Zeitraum. `gleichlauf_absturz`: daran, wie viel mehr als S20 die Messung an den
    Absturz-Tagen anzeigt (`absturz`). `ohne_2020`: Calmar gegen A, wenn die Messung nur von Februar bis April 2020 dasselbe zeigt wie S20 (`gegen_a`: in
    echt). Die letzten beiden sind hinterher gerechnet und erklären nur."""
    alle, spalte = ms.MESSUNGEN, lambda korb, a, n: gewichte(taktik(a, faktor(messer, a, n)), korb)[:, korb.kern]
    zz, (an, d), t = orte(messer, *alle), bremse_greift(messer), messer.markt["nasdaq"].tage
    lnq = [np.log(faktor(messer, a) * messer.sigma("nasdaq", a)) - np.log(messer.sigma("nasdaq", "S20")) for a in alle]
    zeiten = {}
    for ort, (korb, von, bis) in zz.items():
        X = np.stack([spalte(korb, a, "nasdaq") for a in alle], axis=1)
        calmar, doppelt = (viele(korb, X, von, bis, schwelle(A), n * rechner.KOSTEN)["calmar"] for n in (1, 2))
        i = an & (d > SPRUNG) & (t >= tag(von)) & (t <= tag(bis))
        absturz = [float(np.exp(q[i].mean()) - 1) if i.any() else 0.0 for q in lnq]
        guete = tabelle(messer, ["nasdaq"], alle, von, bis)["weg"]
        zeiten[ort] = dict(von=str(von)[:10], calmar=calmar, calmar_doppelt=doppelt, weg=guete, absturz=absturz, absturz_tage=int(i.sum()), gleichlauf_weg=gleichlauf(guete, calmar),
                           gleichlauf_absturz=gleichlauf(absturz, calmar))
    ab = int(np.argmax(np.isfinite(lnq).all(axis=0)))
    f = Falschzeit(messer, "nasdaq", list(zz.values()), ab)
    v, corona = f.ziehe(np.random.default_rng([SAAT, 1]), zahl), im_corona_absturz(t[ab:])
    maerkte = {}
    for gruppe, arten, namen in (("kurs", ms.KURS, ms.NAMEN), ("optionen", ["S20", *ms.OPTIONEN], USA)):
        w = tabelle(messer, namen, arten, "1900-01-01", PRUEFEN[1])["je_zelle"]
        wege = {n: np.mean([w[n, z] for z in ms.ZEITRAEUME], axis=0) for n in namen}
        calmar, von = {}, {}
        for korb in welten.maerkte(messer.R):
            n = korb.welt.rollen[korb.kern]
            if n in namen:
                ms.anheften(korb, messer)
                start = max(erster_tag(korb, messer, a) for a in arten)
                von[n], calmar[n] = str(start)[:10], viele(korb, np.stack([spalte(korb, a, n) for a in arten], axis=1), start, PRUEFEN[1], schwelle(A))["calmar"]
        maerkte[gruppe] = dict(arten=arten, von=von, calmar=calmar, weg=wege, gleichlauf={n: gleichlauf(wege[n], calmar[n]) for n in namen})
    return dict(arten=alle, zeiten=zeiten, probe=[None if a == "S20" else f.probe(q[ab:], v)["p"] for a, q in zip(alle, lnq)], maerkte=maerkte,
                gegen_a=[f.verhaeltnis(q[ab:])[0] for q in lnq], ohne_2020=[f.verhaeltnis(np.where(corona, 0.0, q[ab:]))[0] for q in lnq])


def warum(messer: ms.Messer, art: str) -> dict:
    """Hinterher gerechnet, erklärt nur: An welchen Tagen fehlt der echten Messung, was einer gleich guten erfundenen hilft? `ist` und `soll` sagen, um wie
    viel die echte und die erfundene Messung (ohne Irrtum) dort über S20 liegen. `mit_wissen`: Calmar gegen A, wenn die echte nur an diesen Tagen so viel
    wüsste wie die erfundene."""
    u, m, S = zutaten(messer, art, faktor(messer, art)), messer.markt["nasdaq"], messer.sigma("nasdaq", "S20")
    ab, q, absturz = u["ab"], u["lnq"], u["absturz"]
    an, d = (x[ab:] for x in bremse_greift(messer))
    soll = q.mean() + u["b"] * u["d"]
    f = Falschzeit(messer, "nasdaq", list(orte(messer, art).values()), ab)
    out = dict(art=art, tage=len(d), echt=f.verhaeltnis(q)[0], erfunden=f.verhaeltnis(soll)[0], bremse_an=float(an.mean()), gruppen={}, herkunft={})
    for name, i in (("Absturz-Tage", absturz), ("Bremse greift, es wird unruhiger", an & (d > 0)), ("Bremse greift, es wird ruhiger", an & (d <= 0)), ("Bremse offen oder kein Trend", ~an)):
        w = np.flatnonzero(i)
        neu = np.concatenate([[True], np.diff(w) > 20]) if len(w) else np.zeros(0, bool)
        ist, erfunden = (float(np.exp(x[i].mean()) - 1) if len(w) else None for x in (q, soll))
        out["gruppen"][name] = dict(tage=len(w), beginn=[str(datum(m.tage[ab + j]).date()) for j in w[neu]], ist=ist, soll=erfunden, mit_wissen=f.verhaeltnis(np.where(i, soll, q))[0])
    for name, x in (("ein Viertel Zukunft", d), ("ohne die Absturz-Tage", np.where(absturz, 0.0, d)), ("ohne Februar bis April 2020", np.where(im_corona_absturz(m.tage[ab:]), 0.0, d)),
                    ("nur Anstiege", np.maximum(d, 0)), ("nur Rückgänge", np.minimum(d, 0))):
        s = np.full(len(S), np.nan)
        s[ab:] = S[ab:] * np.exp(0.25 * x)
        out["herkunft"][name] = f.verhaeltnis(0.25 * x + np.log(ms.gleicher_einsatz(m, s, S)))[0]
    return out


def neben(messer: ms.Messer, wahl: dict, zahl: int = ZUEGE) -> dict:
    """Alle Nebenfragen. `qlike`: die Wahl mit dem anderen Fehlermaß und, wenn sie anders ausfällt, wie weit diese Messung gekommen wäre."""
    gruppen = (("kurs", ms.NAMEN, ms.KURS), ("optionen", USA, ["S20", wahl["sieger"], *ms.OPTIONEN]))
    q = waehlen(messer, ms.qlike)
    anders = q["wahl"] if q["wahl"] not in (None, wahl["wahl"]) else None
    return dict(pruefen={name: tabelle(messer, namen, arten, *PRUEFEN) for name, namen, arten in gruppen}, alle=alle_messungen(messer, zahl), geschenkt=geschenkt(messer),
                warum={a: warum(messer, a) for a in dict.fromkeys((wahl["wahl"], wahl["sieger"]))},
                qlike=dict(sieger=q["sieger"], option=q["option"], wahl=q["wahl"], kurs=q["kurs"]["weg"], optionen=q["optionen"]["weg"] if q["optionen"] else None,
                           anders=anders and dict(bestaetigung=bestaetigen(messer, anders), gewinn=einzelheiten(messer, anders), probe=gewinn_probe(messer, anders, zahl),
                                                  maerkte=andere_maerkte(messer, anders))))


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m sim.suche.runde9", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("schritt", choices=("daten", "vorhersage", "gewinn", "probe", "neben", "text", "alles"))
    p.add_argument("--prozesse", type=int, default=3, help="nur für die Eichung der Gewinn-Probe")
    p.add_argument("--zuege", type=int, default=ZUEGE, help="Verschiebungen je Gewinn-Probe")
    p.add_argument("--erfunden", type=int, default=ERFUNDEN, help="erfundene Messungen je Stufe")
    a, t0 = p.parse_args(argv), time.time()
    dran = lambda *schritt: a.schritt in (*schritt, "alles")

    def sichern(name, d):
        d = schlicht(d)
        protokoll.speichere(FAMILIE, name, d)
        print(f"{name}: fertig ({time.time() - t0:.0f} s)", flush=True)
        return d
    if a.schritt != "text" and not angemeldet():
        raise SystemExit(f"„{IM_PROTOKOLL}“ steht noch nicht in suchprotokoll.csv. Erst anmelden, dann rechnen.")
    if dran("daten"):
        ms.holen()
        d = sichern("daten", ms.spannen_pruefen())
        if {n: x["ab"] for n, x in d.items()} != ms.ECHT_AB:
            print("ACHTUNG: Die ersten brauchbaren Jahre passen nicht mehr zu ECHT_AB in messung.py.")
    messer = None if a.schritt in ("daten", "text") else ms.Messer(daten.reihen())
    if dran("vorhersage"):
        w = sichern("wahl", waehlen(messer))
        for art in dict.fromkeys(x for x in (w["wahl"], w["sieger"]) if x):
            sichern("bestaetigung_" + art, bestaetigen(messer, art))
    w = protokoll.lade(FAMILIE, "wahl") or {}
    if dran("gewinn", "probe", "neben") and not w.get("wahl"):
        raise SystemExit("Es ist noch keine Messung gewählt. Erst `vorhersage`, dann der Gewinn. (Schafft dort keine mehr als A, ist die Suche zu Ende.)")
    paar = list(dict.fromkeys((w.get("wahl"), w.get("sieger"))))
    if dran("gewinn"):
        for art in paar:
            sichern("gewinn_" + art, einzelheiten(messer, art))
            sichern("maerkte_" + art, andere_maerkte(messer, art))
    if dran("probe"):
        for art in paar:
            sichern("probe_" + art, gewinn_probe(messer, art, a.zuege))
        sichern("eichung", eichen(messer, w["wahl"], a.erfunden, a.zuege, a.prozesse))
    if dran("neben"):
        sichern("neben", neben(messer, w, a.zuege))
    if dran("text"):
        from sim.suche.runde9_text import text
        print(text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
