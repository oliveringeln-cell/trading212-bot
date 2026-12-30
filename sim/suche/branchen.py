"""US-Branchen: Daten, Prüfwelten, der Baustein „branchen“ und die dritte Zufallsprobe (Suche 4, Familie J „Branchen-Rotation“).

  python -m sim.suche.branchen        Branchen-ETFs holen (nur bis Ende 2020), Umschalttage prüfen. Zeigt keine Kurse und keine Renditen.

Zwei Datenstufen
  French   Tagesrenditen von 12 US-Branchen seit dem 1. Juli 1926 (Kenneth French Data Library), in Dollar, mit Dividenden, nach Börsenwert
           gewichtet, auch pleitegegangene Firmen sind drin. Es gibt nur Schlusskurse: Signal zum Schluss, Handel zum Schluss des NÄCHSTEN Handelstags.
           Gesamtmarkt = Mkt-RF + RF aus derselben Quelle. Umgerechnet wird ab 1971 in Euro (vorher DM). Davor gab es feste Kurse, dort ist alles
           in Dollar gerechnet (der Wechselkurs bleibt einfach stehen).
  ETF      ab Dezember 1998 die neun US-Branchen-ETFs mal Dollarkurs, gehandelt zur nächsten US-Eröffnung. Sobald der Euro-ETF an Xetra regelmäßig
           gehandelt wird (Spalte `ab`), dessen echte Kurse, gehandelt zur nächsten Xetra-Eröffnung. Gesamtmarkt = SXR8.DE (S&P 500), ab Ende 2010.
Signale kommen immer aus Dollar-Reihen mit Dividenden und kennen nur US-Schlusskurse VOR dem Handelstag. So hängt eine Entscheidung nie am Dollarkurs.

Umschalttag (vor jeder Rechnung festgelegt, nur aus dem Umsatz abgeleitet): erstes Quartal, ab dem in jedem Quartal bis Ende 2020 an mindestens
90 % der Xetra-Tage Umsatz war. Vorher steht bei Yahoo an vielen Tagen einfach der alte Kurs, ein Kauf dazu wäre geschenktes Wissen.

Siegel: Ab 2021 gibt es auch hier nichts zu sehen, solange siegel.py nicht gerade die eine erlaubte Rechnung macht.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

from sim.suche import quellen, rechner
from sim.suche.bausteine import BAUSTEINE, TAGE_JE_MONAT, entscheidungstage, registriere, schwankung, schwelle, trend
from sim.suche.daten import SIEGEL_AB, Reihe, _asof, _reihe, _sauber, datum, tag
from sim.suche.welten import Korb, Welt, mehrmarkt
from sim.suche.wertung import LERNEN, PRUEFEN, Pruefstand, mehrwert, rendite_und_ruecksetzer
from sim.suche.zufall import Quelle, p_wert

GESAMT = "Gesamtmarkt"
FRENCH_AB, WERTUNG_AB, EURO_AB, ETF_AB = "1926-06-30", "1927-07-01", "1971-01-01", "1998-12-22"
BLOECKE = [(1927, 1932)] + LERNEN[1:] + PRUEFEN          # wie überall 5 Jahre, nur der erste Block beginnt schon im Juli 1927


@dataclass(frozen=True)
class Branche:
    french: tuple                # Spalten bei French, mehrere zu gleichen Teilen
    us: str                      # US-ETF
    xetra: str                   # ETF in Euro, bei Trading 212 handelbar
    ab: str                      # ab diesem Tag echte Xetra-Kurse


# Zuordnung, vor jeder Rechnung festgelegt: Jeder ETF bekommt die French-Branche, in der die meisten seiner Firmen stehen. „Other“ (Bergbau, Bau,
# Verkehr, Hotels, Dienste) ist ein Sammeltopf, zu dem kein ETF passt, und bleibt draußen.
BRANCHEN = {
    "Technik": Branche(("BusEq",), "XLK", "QDVE.DE", "2016-10-01"),
    "Gesundheit": Branche(("Hlth",), "XLV", "QDVG.DE", "2017-01-01"),
    "Finanzen": Branche(("Money",), "XLF", "QDVH.DE", "2017-01-01"),
    "Energie": Branche(("Enrgy",), "XLE", "QDVF.DE", "2018-01-01"),
    "zyklischer Konsum": Branche(("Durbl", "Shops"), "XLY", "QDVK.DE", "2018-10-01"),     # Autos und Möbel, Handel
    "Basiskonsum": Branche(("NoDur",), "XLP", "2B7D.DE", "2019-07-01"),
    "Industrie": Branche(("Manuf",), "XLI", "2B7C.DE", "2020-01-01"),
    "Grundstoffe": Branche(("Chems",), "XLB", "2B7B.DE", "2020-04-01"),
    "Versorger": Branche(("Utils",), "XLU", "2B7A.DE", "2018-10-01"),
    "Kommunikation": Branche(("Telcm",), "XLC", "IU5C.DE", "2019-10-01"),                 # ETF-Stufe erst ab Juni 2018, davor nur neun Branchen
}
F, S, E = "french:", "signal:", "etf:"       # so heißen die fertigen Reihen in R. French: Kurs und Signal zugleich
KURS = F + "Dollarkurs"
ERSATZ = "ersatz"                            # Funktion (Welt, Rückblick) -> Stärke, wenn nicht die echte zählen soll (LosQuelle, eichung4.py)


# ---------------------------------------------------------------------------
# Rohdaten -> fertige Reihen. Wer R kürzt, kürzt auch die Rohdaten: Es zählt der letzte Tag des S&P 500 in R.
_CACHE: dict = {}


def _french(name: str, bis: int) -> pd.DataFrame:
    d = quellen.lies_french(name)
    d = d[d.index <= datum(bis)]
    if d.isna().any().any() or not d.index.is_monotonic_increasing or d.index.has_duplicates:
        raise ValueError(f"{name}: Lücken oder doppelte Tage")
    return d


def _aus_renditen(name: str, tage: np.ndarray, r: np.ndarray) -> Reihe:
    """Tagesrenditen in % -> Reihe, die am Werktag vor der ersten Rendite bei 1 beginnt. Bis Mai 1952 war auch samstags Handel. Diese Bewegung
    steckt im nächsten Kurs: erst aufzinsen, dann die Samstage weglassen (die Indizes in daten.py haben auch keine)."""
    start = int(tage[0]) - 1
    while (start + 3) % 7 > 4:
        start -= 1
    t, c = np.concatenate([[start], tage]), np.cumprod(np.concatenate([[1.0], 1 + np.asarray(r, float) / 100]))
    werktag = (t + 3) % 7 < 5
    return Reihe(name, t[werktag], c[werktag], c[werktag], np.ones(int(werktag.sum())))


def _etf(symbol: str, bis: int) -> Reihe:
    """Handel zur Eröffnung, ohne frische Eröffnung zum Schluss, Ausschüttungen aus dem bereinigten Kurs: genau wie bei den ETFs in daten.py.
    Gibt es den ETF am Tag `bis` noch nicht, bleibt nur sein erster Tag stehen (wie im Zukunftsblick-Test)."""
    d = _sauber(symbol, quellen.lies_forschung("branchen/" + symbol))
    d = d[d.index <= max(datum(bis), d.index[0])]
    v = (d["adj"] / d["close"]).to_numpy()
    div = np.concatenate([[1.0], v[1:] / v[:-1]])
    r = _reihe(symbol, d, np.where(np.isfinite(div) & (np.abs(div - 1) > 1e-6), div, 1.0), je_tag=True)
    return Reihe(symbol, r.tage, r.tr * r.handel / r.close, r.tr, np.ones(len(r.tage)), r.info)


def kette(us: Reihe, xetra: Reihe, fx: Reihe, ab) -> Reihe:
    """US-ETF mal Dollarkurs, ab dem Tag `ab` der ETF an Xetra. Zusammengefügt am letzten Tag davor, an dem es beide Schlusskurse gibt."""
    f, ab = _asof(us.tage, fx.tage, fx.close), tag(ab)
    h, c = us.handel * f, us.close * f
    beide, n = np.intersect1d(us.tage[us.tage < ab], xetra.tage[xetra.tage < ab]), int(np.searchsorted(xetra.tage, ab))
    t = us.tage
    if len(beide) and n < len(xetra.tage):
        i, j = int(np.searchsorted(us.tage, beide[-1])), int(np.searchsorted(xetra.tage, beide[-1]))
        g = c[i] / xetra.close[j]
        t, h, c = np.concatenate([us.tage[:i + 1], xetra.tage[n:]]), np.concatenate([h[:i + 1], xetra.handel[n:] * g]), np.concatenate([c[:i + 1], xetra.close[n:] * g])
    return Reihe(us.name, t, h, c, np.ones(len(t)))


def _baue(R: dict, bis: int) -> dict[str, Reihe]:
    m, b = _french("F-F_Research_Data_Factors_daily", bis), _french("12_Industry_Portfolios_daily", bis)
    if not m.index.equals(b.index):
        raise ValueError("Gesamtmarkt und Branchen haben verschiedene Tage")
    t = b.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    out = {F + GESAMT: _aus_renditen(F + GESAMT, t, (m["Mkt-RF"] + m["RF"]).to_numpy())}
    for n, x in BRANCHEN.items():
        out[F + n] = _aus_renditen(F + n, t, b[list(x.french)].mean(axis=1).to_numpy())
    fx, sp = R["eur_je_usd"], R["sp500"]
    i = int(np.searchsorted(fx.tage, tag(EURO_AB)))
    out[KURS] = Reihe(KURS, fx.tage[i:], fx.close[i:], fx.close[i:], np.ones(len(fx.tage) - i))
    out[S + GESAMT] = Reihe(S + GESAMT, sp.tage, sp.tr, sp.tr, np.ones(len(sp.tage)))
    for n, x in BRANCHEN.items():
        out[S + n] = _etf(x.us, bis)
        out[E + n] = kette(out[S + n], _etf(x.xetra, bis), fx, x.ab)
    return out


def dazu(R: dict) -> dict:
    """R samt Branchen-Reihen. Zufallsmärkte bringen ihre eigenen mit."""
    if F + GESAMT in R:
        return R
    bis = int(R["sp500"].tage[-1])
    if bis >= tag(SIEGEL_AB):
        from sim.suche import siegel
        if not siegel.offen():
            raise siegel.SiegelFehler("Branchen-Zahlen ab 2021 sind versiegelt, genau wie die Kurse.")
    if bis not in _CACHE:
        _CACHE[bis] = _baue(R, bis)
    return {**R, **_CACHE[bis]}


# ---------------------------------------------------------------------------
# Prüfwelten
def _fest_davor(fx: Reihe) -> Reihe:
    """Vor dem ersten Tag gilt der erste Kurs, also keine Umrechnung: So wird bis Ende 1970 in Dollar gerechnet."""
    a = np.concatenate([[tag("1900-01-01")], fx.tage]), np.concatenate([fx.close[:1], fx.close])
    return Reihe(fx.name, a[0], a[1], a[1], np.ones(len(a[0])))


def welt_french(R: dict) -> Welt:
    R = dazu(R)
    fx = _fest_davor(R[KURS])
    w = mehrmarkt("US-Branchen", "US-Branchen", [(n, "aktie" if n == GESAMT else "branche", R[F + n], fx, R[F + n]) for n in (GESAMT, *BRANCHEN)], FRENCH_AB)
    w.start = int(np.searchsorted(w.tage, tag(WERTUNG_AB)))
    w.ersatz = R.get(ERSATZ)
    return w


def welt_etf(R: dict, nur_us: bool = False) -> Welt:
    """nur_us: ohne Umschalten auf Xetra, nur zum Vergleich."""
    R = dazu(R)
    w = mehrmarkt("ETF Branchen", "Euro-ETF", [(GESAMT, "aktie", R["SXR8.DE"], None, R[S + GESAMT])]
                  + [(n, "branche", *((R[S + n], R["eur_je_usd"]) if nur_us else (R[E + n], None)), R[S + n]) for n in BRANCHEN], ETF_AB, start=1)
    w.ersatz = R.get(ERSATZ)
    return w


def lernkorb(R: dict) -> list[Korb]:
    """Gelernt wird nur mit den Branchen. „Halten“ in der Bewertungsformel heißt damit: alle zehn zu gleichen Teilen."""
    return [Korb(welt_french(R), ohne=(GESAMT,))]


def handel(R: dict) -> Korb:
    """Für die Gates. Halten = Gesamtmarkt (SXR8.DE), feste Mischung = alle Branchen zu gleichen Teilen."""
    return Korb(welt_etf(R))


# ---------------------------------------------------------------------------
# Baustein „branchen“
def _spalten(w: Welt, name: str, f) -> np.ndarray:
    """Kennzahl f(k) für alle Anlagen nebeneinander (T,K)."""
    return w.merke(("spalten", name), lambda: np.stack([f(k) for k in range(w.K)], axis=1))


def staerke(w: Welt, monate: tuple) -> np.ndarray:
    """Mittel der Renditen über mehrere Monatslängen (21 Handelstage je Monat), in Dollar mit Dividenden, bis zum letzten Schluss vor dem Handelstag."""
    if getattr(w, "ersatz", None) is not None:
        return w.merke(("ersatz", monate), lambda: w.ersatz(w, monate))

    def f():
        out = np.zeros((w.T, w.K))
        for k, (x, karte) in enumerate(w.sig):
            for m in monate:
                alt = karte - TAGE_JE_MONAT * m
                out[:, k] += np.where(alt >= 0, x[np.maximum(karte, 0)] / x[np.maximum(alt, 0)] - 1, np.nan)
        return out / len(monate)
    return w.merke(("sig_staerke", monate), f)


def auswahl(p: dict, korb: Korb, i: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(zugelassen, Zielgewichte), je (Tage i, Anlagen).
    monate      Rückblick für die Stärke
    anzahl      so viele Plätze, jeder gleich viel wert. Es gewinnen die stärksten unter den zugelassenen Branchen
    filter      branche: zugelassen nur über dem eigenen 200-Tage-Durchschnitt
                markt:   alle zugelassen, aber vom Soll bleibt nur der Anteil der drei Durchschnitte (50, 150, 200 Tage), über denen der Gesamtmarkt liegt
                keiner:  alle zugelassen, immer voll investiert
    gewichtung  gleich: Plätze gleich groß. risiko: Plätze nach 1 / Schwankung (63 Tage), zusammen gleich viel Geld
    bremse      an: Platz mal min(1, 20 % / Schwankung der Branche aus 20 Tagen), wie bei Kandidat A
    Was dadurch frei bleibt, ist Bargeld."""
    w = korb.welt
    gestern = np.maximum(i - 1, 0)
    da = np.array([c == "branche" for c in w.klassen]) & korb.aktiv & w.da[i] & w.da[gestern] & (i > 0)[:, None]
    M = staerke(w, p["monate"])[i]
    gut = np.logical_and(da, np.isfinite(M))                                    # nicht `da & …`: Mit altem numpy unter Python 3.14 überschriebe das da (fallen.md)
    if p["filter"] == "branche":
        gut &= _spalten(w, "trend200", lambda k: trend(w, k, 200))[i] > 0
    plaetze = np.minimum(p["anzahl"], np.maximum(da.sum(1), 1))[:, None]
    rang = np.argsort(np.argsort(-np.where(gut, M, -np.inf), axis=1, kind="stable"), axis=1, kind="stable")
    nimm = np.logical_and(gut, rang < plaetze)                                  # ebenso: gut wird mit zurückgegeben
    W = nimm / plaetze
    with np.errstate(invalid="ignore", divide="ignore"):
        if p["gewichtung"] == "risiko":
            s = _spalten(w, "schwankung63", lambda k: schwankung(w, k, 63))[i]
            kehr = np.where(np.logical_and(nimm, s > 0), 1 / s, 0.0)            # ebenso: nimm kommt gleich noch einmal
            W = np.where(nimm, kehr / np.maximum(kehr.sum(1, keepdims=True), 1e-300), 0.0) * W.sum(1, keepdims=True)
        if p["bremse"] == "an":
            s = _spalten(w, "schwankung20", lambda k: schwankung(w, k, 20))[i]
            W = W * np.where(np.isfinite(s), np.minimum(1.0, 20 / np.maximum(s, 1e-9)), 0.0)
    if p["filter"] == "markt":
        m = w.rollen.index(GESAMT)
        W = W * (sum(trend(w, m, n)[i] for n in (50, 150, 200)) / 3)[:, None]
    return gut, W


FILTER_ZAHLEN = {"keiner": 0, "branche": 1, "markt": 3}          # frei wählbare Zahlen je Filter, für die Komplexitäts-Strafe
registriere("branchen", 1, lambda p, korb: auswahl(p, korb, np.arange(korb.welt.T))[1],
            lambda p: len(p["monate"]) + 1 + FILTER_ZAHLEN[p["filter"]] + (p["gewichtung"] == "risiko") + 2 * (p["bremse"] == "an"))
BAUSTEINE["branchen"]["klassen"] = ("branche",)


# ---------------------------------------------------------------------------
# Prüfstand: dieselbe Bewertungsformel wie immer (wertung.py), nur schneller, weil einmal im Monat entschieden wird
def zellen(stand: Pruefstand, E: np.ndarray) -> np.ndarray:
    """Kontoverläufe (T,V) -> Mehrwert je Spalte und Zelle (V, Zellen). Nur für Prüfstände mit einem einzigen Korb, wie bei J und K."""
    k, = stand.koerbe
    M = np.zeros((E.shape[1], len(stand.zellen)))
    for b, a, z, j in stand.ab[id(k)]:
        M[:, stand.nr[(b, 0)]] = mehrwert(*rendite_und_ruecksetzer(E, a, z, j), *stand.h[id(k)][b])
    return M


class Monatsstand(Pruefstand):
    def __init__(self, koerbe: list, kosten: float = rechner.KOSTEN):
        super().__init__(koerbe, BLOECKE, kosten)

    def _halten(self):
        self.h = {}
        for k in self.koerbe:
            W = rechner.halten_gewichte(k)
            i = np.flatnonzero(~np.isnan(W).any(1))
            e = rechner.lauf_selten(k.welt.on, k.welt.idt, i, W[i][:, None], 0.0, self.kosten)[0]
            self.h[id(k)] = {b: rendite_und_ruecksetzer(e, a, z, j) for b, a, z, j in self.ab[id(k)]}

    def aus_zielen(self, ziele, h) -> np.ndarray:
        """Mehrwert je Spalte und Zelle (V, Zellen). ziele(korb, Entscheidungstage) -> (Entscheidungen, V, Anlagen)."""
        k, = self.koerbe
        i = monatstage(k.welt)
        return zellen(self, rechner.lauf_selten(k.welt.on, k.welt.idt, i, ziele(k, i), h, self.kosten)[0])

    def _stueck(self, taktiken):
        if any(set(t) != {"branchen", "takt", "schwelle"} or t["takt"]["takt"] != "monat" for t in taktiken):
            raise ValueError("Der schnelle Prüfstand kann nur monatliche Branchen-Taktiken")
        return self.aus_zielen(lambda k, i: np.stack([auswahl(t["branchen"], k, i)[1] for t in taktiken], axis=1), np.array([schwelle(t) for t in taktiken]))


def monatstage(w: Welt) -> np.ndarray:
    return np.flatnonzero(entscheidungstage(w, "monat"))


# ---------------------------------------------------------------------------
# Zufallsproben
SPALTEN = (GESAMT, *BRANCHEN)                # Reihenfolge der Anlagen in den Welten von J


def spalten_nr(w: Welt) -> list[int]:
    """Zu jeder Anlage der Welt ihre Nummer in SPALTEN. Der Nasdaq (nur bei K) bekommt irgendeine: Als Branche wird er nie gewählt."""
    return [SPALTEN.index(r) if r in SPALTEN else 0 for r in w.rollen]


class LosQuelle:
    """Nur zur Information: echte Kurse, aber in der ganzen Suche entscheidet statt der Stärke ein Los, jeden Monat und je Rückblick neu gezogen. Es hängt
    an Tag und Branche: K rechnet die in J ausgesuchte Regel mit demselben Los, mit dem sie dort gewonnen hat."""

    def __init__(self, R: dict):
        self.R, self.tage = R, welt_french(R).tage

    def mische(self, rng) -> dict:
        saat = int(rng.integers(2 ** 62))

        def los(w, monate):
            L = np.random.default_rng([saat, *monate]).random((len(self.tage), len(SPALTEN)))
            return L[np.minimum(np.searchsorted(self.tage, w.tage), len(L) - 1)][:, spalten_nr(w)]
        return {**self.R, ERSATZ: los}


def quelle(R: dict, art: str):
    """Zufallsmärkte für Probe 1 und 2: Gesamtmarkt, alle Branchen und der Dollarkurs bekommen dieselben Stücke. Was zusammen steigt und fällt, bleibt
    zusammen. Weg sind nur Trends und Stärke, die länger als ein Stück dauern."""
    R = dazu(R)
    return LosQuelle(R) if art == "lossuche" else Quelle(R, art, namen=[F + GESAMT, *(F + n for n in BRANCHEN), KURS])


def losen(gut: np.ndarray, W: np.ndarray, n: int, rng, los: np.ndarray | None = None) -> np.ndarray:
    """n-mal dieselben Gewichte an denselben Tagen, aber auf zufällig gezogene unter den zugelassenen Branchen verteilt: (Entscheidungen, n, Anlagen).
    los: fertige Zufallszahlen statt rng, damit zwei Welten im selben Monat dasselbe Los bekommen."""
    los = np.where(gut[:, None, :], rng.random((len(W), n, W.shape[1])) if los is None else los, np.inf)
    platz = np.argsort(los, axis=2, kind="stable")                              # zuerst die zugelassenen in zufälliger Reihenfolge
    out = np.zeros(los.shape)
    np.put_along_axis(out, platz, np.broadcast_to(-np.sort(-W, axis=1)[:, None, :], los.shape), axis=2)
    return out


def zufallswahl(taktik: dict, korb: Korb, n: int, saat, kosten: float = rechner.KOSTEN, stueck: int = 250) -> dict:
    """Dritte Probe (zählt mit): dieselbe Regel, dieselben Handelstage, derselbe investierte Anteil, aber jeden Monat zufällig gewählte statt der
    stärksten Branchen. Verglichen wird der Wert nach der Bewertungsformel über „Lernen“ und „Prüfen“, wie in den anderen Proben. Zwei Fassungen:
      mit Kosten    wie im Auftrag
      ohne Kosten   Wer jeden Monat lost, wechselt öfter und zahlt mehr. Ohne Kosten bleibt nur die Frage: Waren die starken Branchen besser?
    Beide müssen bestanden sein, p ist das schlechtere von beiden."""
    i, h = monatstage(korb.welt), schwelle(taktik)
    gut, W = auswahl(taktik["branchen"], korb, i)
    staende = {"mit Kosten": Monatsstand([korb], kosten), "ohne Kosten": Monatsstand([korb], 0.0)}
    rng, zz = np.random.default_rng(saat), {a: [s.aus_zielen(lambda k, i: W[:, None], h)] for a, s in staende.items()}
    for ab in range(0, n, stueck):
        Z = losen(gut, W, min(stueck, n - ab), rng)
        for a, s in staende.items():
            zz[a].append(s.aus_zielen(lambda k, i: Z, h))
    return auswerten({a: s.wert(np.concatenate(zz[a]), [taktik] * (n + 1), nur_lernen=False) for a, s in staende.items()})


def auswerten(werte: dict) -> dict:
    """werte: Fassung -> Werte nach der Bewertungsformel, zuerst die echte Regel, dann die Ziehungen. Es zählt das schlechtere p."""
    out = {a: dict(echt=float(w[0]), p=p_wert(w[0], w[1:]), mitte=float(np.median(w[1:])), p95=float(np.quantile(w[1:], 0.95)), hoechster=float(w[1:].max()),
                   werte=np.round(w[1:], 5).tolist()) for a, w in werte.items()}
    return dict(p=max(x["p"] for x in out.values()), n=len(next(iter(werte.values()))) - 1, fassungen=out)


# ---------------------------------------------------------------------------
# Technik der ETF-Daten
def umschaltquartal(umsatz: pd.Series, xetra_tage: pd.DatetimeIndex, grenze: float = 0.9) -> str | None:
    """Regel aus dem Kopf der Datei. umsatz: Umsatz je Tag, xetra_tage: alle Handelstage bis Ende 2020."""
    q = (umsatz.reindex(xetra_tage, fill_value=0.0) > 0).groupby(xetra_tage.to_period("Q")).mean()
    schlecht = np.flatnonzero((q < grenze).to_numpy())
    n = schlecht[-1] + 1 if len(schlecht) else 0
    return str(q.index[n].start_time.date()) if n < len(q) else None


def bereit() -> None:
    """Vor dem Öffnen des Siegels: Gibt es alle Rohdaten ab 2021? Schaut nur auf den letzten Tag der Dateien, nie auf Werte."""
    from sim.suche.siegel import SiegelFehler
    ende = quellen.lies_forschung("^GSPC").index[-1]
    for x in BRANCHEN.values():
        for s in (x.us, x.xetra):
            letzter = quellen.lies_forschung("branchen/" + s).index[-1]
            if (ende - letzter).days > 7:
                raise SiegelFehler(f"{s} endet schon am {letzter.date()}, die Kurse erst am {ende.date()}. Erst holen: quellen.branchen_holen(..., bis=None, neu=True)")


def main() -> int:
    b = quellen.branchen_holen([s for x in BRANCHEN.values() for s in (x.us, x.xetra)])
    vor = lambda d: d[d.index < SIEGEL_AB]
    xetra = vor(quellen.lies_forschung("EXS1.DE")).index
    xetra, gut = xetra[xetra >= "2015-10-01"], True
    print("Branche             French          US-ETF  Beginn      Xetra-ETF  Beginn      echte Xetra-Kurse ab")
    for n, x in BRANCHEN.items():
        d = vor(quellen.lies_forschung("branchen/" + x.xetra))
        ab = umschaltquartal(d["volume"], xetra)
        gut &= ab == x.ab
        print(f"{n:19s} {' + '.join(x.french):15s} {x.us:7s} {b[x.us]['von']}  {x.xetra:10s} {d.index[0].date()}  {x.ab}  {'ok' if ab == x.ab else f'FALSCH, die Regel sagt {ab}'}")
    return 0 if gut else 1


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    sys.exit(main())
