"""Suche 5: Kandidat A auf Faktor-Portfolios (Bericht: gemeinsam/wissen/taktik-suche-5.md). Daten, Welten, Konten und die erfundenen Faktoren.

Basiswerte (Kenneth French, täglich, mit Dividenden, in Dollar, nur bis 2020-12-31)
  Momentum   große US-Firmen mit starkem Kurs (12 bis 1 Monat zurück), `6_Portfolios_ME_Prior_12_2_Daily`, Spalte BIG HiPRIOR, ab 1926-11-03
  Qualität   große US-Firmen mit hohem Gewinn, `6_Portfolios_ME_OP_2x3_daily`, Spalte BIG HiOP, ab 1963-07-01
  Hälfte     je zur Hälfte, täglich angeglichen (Mittel der Tagesrenditen, wie bei den Branchen aus zwei Spalten in branchen.py)
  Gesamtmarkt  Mkt-RF + RF aus `F-F_Research_Data_Factors_daily`, der Vergleich. RF ist auch der Zins für freies Geld.
Gebühr im Jahr: Faktoren 0,30 %, Gesamtmarkt 0,07 %, je Kalendertag abgezogen. Kosten je Rundreise 0,1 % (rechner.KOSTEN).

Kandidat A ist überall dieselbe Funktion: bausteine.gewichte(vergleich.A, Korb). Die Welten baut welten.mehrmarkt aus Reihen von
branchen._aus_renditen, genau wie in branchen.welt_french: Signal aus dem Schluss VOR dem Handelstag, gehandelt zum Schluss des Handelstags.
Das Signal vom Schluss t wirkt also erst auf die Rendite von t+2 (wie bei Oliver, etwas ungünstiger als der Bot, der morgens handelt).

Zins: Das Konto rechnet in „Geldmarkt-Einheiten“: Jeder Kurs wird durch den Zinsindex geteilt, Bargeld bringt dort 0 %. Danach wird mit dem
Zinsindex zurückgerechnet. Das ist genau dasselbe wie Bargeld mit Zins, für alle Konten gleich, und rechner.lauf bleibt unverändert.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from sim.suche import pruefung, rechner, suche
from sim.suche.bausteine import gewichte, schwelle
from sim.suche.branchen import _aus_renditen, _french
from sim.suche.daten import SIEGEL_AB, Reihe, _asof, datum, kalender, tag
from sim.suche.vergleich import A
from sim.suche.welten import Korb, Welt, mehrmarkt

BIS = "2020-12-31"
MOM, QUAL, HALB, MARKT, NASDAQ = "Momentum", "Qualität", "Hälfte", "Gesamtmarkt", "Nasdaq-100"
BASIS = (MOM, QUAL, HALB)
SIGNAL = ("selbst", "markt")
VARIANTEN = [(b, s) for b in BASIS for s in SIGNAL]
GEBUEHR = {MOM: 0.30, QUAL: 0.30, HALB: 0.30, MARKT: 0.07}       # % im Jahr
LERNEN_BIS, PRUEFEN = "2012-12-31", pruefung.PRUEFEN
ZINS = (False, True)                                              # Hauptfassung ohne Zins, dann mit RF auf beiden Seiten
NACHBARN = suche.lade_familie("trend_schwankung").nachbarn(A)     # acht Nachbarn: Durchschnitte, Fenster, Ziel, Schwelle je einen Schritt
H_A = schwelle(A)
DATEIEN = {"markt": "F-F_Research_Data_Factors_daily", MOM: ("6_Portfolios_ME_Prior_12_2_Daily", "BIG HiPRIOR"), QUAL: ("6_Portfolios_ME_OP_2x3_daily", "BIG HiOP")}


# ---------------------------------------------------------------------------
# Rohdaten
def roh(bis: str = BIS, lies=None) -> pd.DataFrame:
    """Tagesrenditen in % (brutto, vor Gebühr): mkt, rf, mom, qual (leer vor 1963-07). Ab dem ersten Momentum-Tag.
    lies: Ersatz für branchen._french (Tests)."""
    if tag(bis) >= tag(SIEGEL_AB):
        from sim.suche import siegel
        if not siegel.offen():
            raise siegel.SiegelFehler("Faktor-Renditen ab 2021 sind versiegelt.")
    lies = lies or _french
    m = lies(DATEIEN["markt"], tag(bis))
    p, o = (lies(DATEIEN[x][0], tag(bis))[DATEIEN[x][1]] for x in (MOM, QUAL))
    for x, n in ((p, MOM), (o, QUAL)):
        da = m.index[m.index >= x.index[0]]
        if not x.index.equals(da):
            raise ValueError(f"{n}: andere Handelstage als der Gesamtmarkt")
    d = pd.DataFrame({"mkt": m["Mkt-RF"] + m["RF"], "rf": m["RF"]})
    d["mom"], d["qual"] = p, o
    return d[d.index >= p.index[0]]


def netto(r: np.ndarray, gebuehr: float, tage: np.ndarray) -> np.ndarray:
    """Tagesrendite in % nach Gebühr (% im Jahr), je Kalendertag seit dem letzten Handelstag."""
    dt = np.diff(np.concatenate([[tage[0] - 1], tage]))
    return 100 * ((1 + np.asarray(r, float) / 100) * (1 - gebuehr / 100) ** (dt / 365.25) - 1)


def reihen(d: pd.DataFrame) -> dict[str, Reihe]:
    """Fertige Kursreihen nach Gebühr (Momentum, Qualität, Hälfte, Gesamtmarkt) und der Zinsindex."""
    t = d.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    q = d["qual"].notna().to_numpy()
    out = {MARKT: _aus_renditen(MARKT, t, netto(d["mkt"].to_numpy(), GEBUEHR[MARKT], t)),
           MOM: _aus_renditen(MOM, t, netto(d["mom"].to_numpy(), GEBUEHR[MOM], t)),
           "zins": _aus_renditen("zins", t, d["rf"].to_numpy())}
    if q.any():
        out[QUAL] = _aus_renditen(QUAL, t[q], netto(d["qual"].to_numpy()[q], GEBUEHR[QUAL], t[q]))
        out[HALB] = _aus_renditen(HALB, t[q], netto(((d["mom"] + d["qual"]) / 2).to_numpy()[q], GEBUEHR[HALB], t[q]))
    return out


def qqq(df: pd.DataFrame) -> Reihe:
    """Nasdaq-100 als QQQ (Yahoo, bereinigter Kurs mit Dividenden und nach Fondsgebühr), Schluss zu Schluss wie die French-Reihen."""
    a = df["adj"].to_numpy(float)
    t = df.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    return _aus_renditen(NASDAQ, t[1:], 100 * (a[1:] / a[:-1] - 1))


# ---------------------------------------------------------------------------
# Welten und Konten
def welt(kurs: Reihe, signal: Reihe, name: str | None = None, start: int | None = None) -> Welt:
    """Eine Anlage: gehandelt wird `kurs`, Trend und Schwankung kommen aus `signal` (dieselbe Reihe oder der Gesamtmarkt)."""
    return mehrmarkt(name or kurs.name, "Faktor", [(kurs.name, "aktie", kurs, None, signal)], datum(kurs.tage[0]), start=start)


def variante(R: dict, basis: str, signal: str) -> Welt:
    return welt(R[basis], R[basis] if signal == "selbst" else R[MARKT], f"A auf {basis}, Signal {signal}")


def zinsfaktor(w: Welt, zins: Reihe) -> np.ndarray:
    """Zinsfaktor je Tag der Welt (vom letzten Handelstag bis heute). Am ersten Tag 1."""
    z = _asof(w.tage, zins.tage, zins.close)
    f = np.ones(w.T)
    f[1:] = z[1:] / z[:-1]
    return f


def gewichte_a(w: Welt, taktik: dict = A) -> np.ndarray:
    """Soll von Kandidat A (oder eines Nachbarn): dieselbe Funktion wie in allen Suchen."""
    return gewichte(taktik, Korb(w))


def lauf(on: np.ndarray, idt: np.ndarray, W: np.ndarray, zf: np.ndarray, tage: np.ndarray, von, bis, h: float, kosten: float = rechner.KOSTEN,
         mit_zins: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray, slice]:
    """Viele Konten mit gleichem Kalender auf einmal. on, idt, W: (T, P). Gibt (Konto (T', P), Umsatz (P,), Verkäufe (P,), Zeitraum) zurück.
    Ohne Zins genau pruefung.konto, mit Zins in Geldmarkt-Einheiten (siehe oben)."""
    s = rechner.zeitraum(tage, von, bis)
    X = pruefung._erste_zeile(W[:s.stop], s.start)
    o, z = on[s], zf[s]
    if mit_zins:
        o = o / z[:, None]
    E, u, v = rechner.lauf(o[:, :, None], idt[s][:, :, None], X[:, :, None, None], h, kosten)
    E = E[:, :, 0]
    if mit_zins:
        E = E * np.cumprod(np.concatenate([[1.0], z[1:]]))[:, None]
    return E, u[:, 0], v[:, 0], s


def konto(w: Welt, W: np.ndarray, zf: np.ndarray, von, bis, h: float = H_A, kosten: float = rechner.KOSTEN, mit_zins: bool = False) -> dict:
    """Ein Konto mit allen Kennzahlen (rechner.kennzahlen)."""
    E, u, v, s = lauf(w.on, w.idt, W, zf, w.tage, von, bis, h, kosten, mit_zins)
    k = rechner.kennzahlen(E[:, 0], w.tage[s], u[0], v[0])
    k["_konto"], k["_tage"] = E[:, 0], w.tage[s]
    return k


def halten(w: Welt, zf: np.ndarray, von, bis, mit_zins: bool = False) -> dict:
    return konto(w, pruefung.fest(Korb(w), [0]), zf, von, bis, 0.0, mit_zins=mit_zins)


def calmar(E: np.ndarray, tage: np.ndarray) -> np.ndarray:
    """Calmar je Spalte, wie rechner.kennzahlen (Konto startet bei 1, ohne Verlust: unendlich)."""
    e = np.concatenate([np.ones((1, E.shape[1])), E])
    jahre = max((tage[-1] - tage[0]) / 365.25, 1e-9)
    cagr = e[-1] ** (1 / jahre) - 1
    mdd = (e / np.maximum.accumulate(e, axis=0) - 1).min(0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(mdd < 0, cagr / -mdd, np.inf)


def jahre_plus(E: np.ndarray, tage: np.ndarray) -> np.ndarray:
    """Anteil der Kalenderjahre im Plus je Spalte, wie rechner.kennzahlen."""
    j = kalender(tage).year.to_numpy()
    enden = np.flatnonzero(np.concatenate([j[1:] != j[:-1], [True]]))
    stand = np.concatenate([np.ones((1, E.shape[1])), E[enden]])
    return (stand[1:] > stand[:-1]).mean(0)


def erster_tag(w: Welt) -> pd.Timestamp:
    """Erster gewerteter Tag: nach dem Vorlauf für die Durchschnitte (welten.VORLAUF)."""
    return datum(w.tage[w.start])


# ---------------------------------------------------------------------------
# Erfundene Faktoren
def beta_je_jahr(art: str) -> bool:
    if art not in ("jahr", "fest"):
        raise ValueError(art)
    return art == "jahr"


class Erfinder:
    """Zerlegt jeden echten Faktor je Kalenderjahr y in  Faktor - RF = a_y + b_y (Markt - RF) + Rest,  Rest = s_y * z.
    Ein erfundener Faktor behält b_y, s_y und den echten Markt, bekommt aber neu gewürfelte z in Stücken von `block` Handelstagen, Mittel null,
    dazu `aufschlag` % im Jahr. Momentum und Qualität ziehen ab 1963 dieselben Stücke (ihr Zusammenhang bleibt), davor zieht Momentum allein.
    Der Aufschlag des echten Faktors (`echter_aufschlag`) ist das Mittel von a_y + Rest, aufs Jahr gerechnet.
    beta="fest" (nur zur Information, nicht angemeldet): ein Beta und ein a über die ganze Zeit, nur die Restschwankung je Jahr. Dann zählt auch, dass
    der echte Faktor in manchen Jahren stärker mit dem Markt läuft als in anderen, als Aufschlag."""

    def __init__(self, d: pd.DataFrame, beta: str = "jahr"):
        self.d, self.beta = d, beta
        self.jahr = d.index.year.to_numpy()
        tage = d.index.to_numpy().astype("datetime64[D]").astype(np.int64)
        self.je_jahr = len(d) / ((tage[-1] - tage[0] + 1) / 365.25)
        self.xm = (d["mkt"] - d["rf"]).to_numpy() / 100
        self.q0 = int(np.argmax(d["qual"].notna().to_numpy()))
        self.teile = {}
        for n, spalte in (("mom", "mom"), ("qual", "qual")):
            x = (d[spalte] - d["rf"]).to_numpy() / 100
            da = np.isfinite(x)
            b, s, z, a = np.full(len(x), np.nan), np.full(len(x), np.nan), np.full(len(x), np.nan), np.full(len(x), np.nan)
            alle = np.flatnonzero(da)
            fest_b = np.cov(x[alle], self.xm[alle])[0, 1] / np.var(self.xm[alle], ddof=1)
            fest_a = x[alle].mean() - fest_b * self.xm[alle].mean()
            for y in np.unique(self.jahr[da]):
                i = np.flatnonzero(np.logical_and(self.jahr == y, da))
                xm, xf = self.xm[i], x[i]
                beta = np.cov(xf, xm)[0, 1] / np.var(xm, ddof=1) if beta_je_jahr(self.beta) else fest_b
                alpha = xf.mean() - beta * xm.mean() if beta_je_jahr(self.beta) else fest_a
                rest = xf - alpha - beta * xm
                b[i], s[i], a[i] = beta, rest.std(ddof=1), alpha
                z[i] = rest / rest.std(ddof=1)
            self.teile[n] = dict(b=b, s=s, z=z, a=a, x=x, da=da)

    def echter_aufschlag(self, n: str, von=None, bis=None) -> float:
        """% im Jahr, brutto: Mittel von (Faktor - RF) - b_y (Markt - RF)."""
        t = self.teile[n]
        m = t["da"].copy()
        if von is not None:
            m = np.logical_and(m, self.d.index >= pd.Timestamp(von))
        if bis is not None:
            m = np.logical_and(m, self.d.index <= pd.Timestamp(bis))
        return float(100 * (t["x"][m] - t["b"][m] * self.xm[m]).mean() * self.je_jahr)

    def _stuecke(self, rng, ziel: int, pool: np.ndarray, block: int) -> np.ndarray:
        """Indizes für `ziel` Tage aus aneinandergereihten Stücken des Pools."""
        n = -(-ziel // block)
        anfang = rng.integers(0, len(pool) - block + 1, n)
        return pool[(anfang[:, None] + np.arange(block)).ravel()[:ziel]]

    def ziehe(self, rng, block: int, aufschlag: float = 0.0) -> pd.DataFrame:
        """Ein erfundener Datensatz wie `roh`: mkt und rf echt, mom und qual erfunden."""
        T, q0 = len(self.d), self.q0
        alle, gemeinsam = np.arange(T), np.arange(q0, T)
        i_mom = np.concatenate([self._stuecke(rng, q0, alle, block), self._stuecke(rng, T - q0, gemeinsam, block)])
        i_qual = np.concatenate([np.zeros(q0, int), i_mom[q0:]])
        out = self.d.copy()
        rf = self.d["rf"].to_numpy()
        for n, idx in (("mom", i_mom), ("qual", i_qual)):
            t = self.teile[n]
            da = t["da"]
            rest = np.where(da, t["s"] * t["z"][idx], np.nan)
            rest = rest - np.nanmean(rest)
            x = t["b"] * self.xm + rest + aufschlag / 100 / self.je_jahr
            out[n] = np.where(da, 100 * x + rf, np.nan)
        return out


# ---------------------------------------------------------------------------
def kennzahl_zeile(k: dict) -> dict:
    """Was der Bericht je Konto braucht."""
    return dict(monat=k["monat"], jahr=k["jahr"], dd=k["dd"], calmar=pruefung._calmar(k), jahre_plus=k["jahre_plus"], verkaeufe=k.get("verkaeufe"),
                schwankung=k["schwankung"], umsatz_jahr=k.get("umsatz_jahr"), je_jahr=k["je_jahr"])
