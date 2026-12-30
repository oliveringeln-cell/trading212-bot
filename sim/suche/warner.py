"""Frühwarner: Informationen, die nicht aus dem Kurs des gehandelten Marktes stammen (Suche 3, Familien F, G, H).

Fertige Reihen je Gruppe (eine Gruppe = eine Familie), jede mit einer Zahl je Tag:
  marktbreite   breite200, breite50, hochtief10          aus den Kursen der S&P-500-Mitglieder zum Stichtag, siehe breite.py
  kreditklima   aufschlag50/100/200   so viele % liegt der Risikoaufschlag von Firmenanleihen (BAA10Y) über seinem eigenen Durchschnitt
                anstieg               so viele % liegt er über seinem tiefsten Wert der letzten 252 Werte
                kurve6/12/24          kleinster Wert der Zinskurve (T10Y3M) in den letzten 6, 12, 24 Monaten (21 Werte je Monat)
  angstkurve    angst1, angst5        100 x VIX / VIX3M, Tageswert und Mittel aus 5 Tagen. Vor dem 17.7.2006 gibt es keinen VIX3M, dort
                                      gilt der Ersatz 65 + 0,29 x (100 x VIX / 63-Tage-Durchschnitt des VIX), einmal angepasst an 2006 bis 2012
                vix126                100 x VIX / 126-Tage-Durchschnitt des VIX
                vixreal               100 x VIX / tatsächliche Schwankung des S&P 500 aus 20 Tagen (Rechnung wie bei A)

Was ist wann bekannt? `tage` einer Reihe ist der Tag, an dessen ABEND der Wert bekannt ist. Gehandelt wird frühestens am nächsten
Handelstag des Marktes. FRED veröffentlicht erst am Folgetag, deshalb steht ein Wert dort unter dem nächsten Beobachtungstag. Gehandelt
wird also zwei Handelstage nach dem Tag, für den er gilt.

Zufallsproben: was sie prüfen und was nicht
  1. `zufall` (4 Wochen) und `zusatzprobe` (12 Wochen): Kurse UND Warner stammen aus denselben gezogenen Wochenstücken. Damit der
     Warner im Zufallsmarkt einen ähnlichen Verlauf hat wie in echt (lange ruhig, dann Monate schlecht), wird er dort neu gerechnet:
       marktbreite   aus den Tagesbewegungen aller Aktien in den gezogenen Stücken
       kreditklima   aus den Tagesänderungen in den gezogenen Stücken, mit der echten Rückkehr zum Mittelwert (rund 0,2 % je Tag)
       angstkurve    der fertige Wert des Vorlage-Tags. Diese Kennzahlen vergessen innerhalb weniger Wochen
     Zerstört wird alles, was länger als ein Stück wirkt: der Trend, von dem A lebt, und jede Vorwarnzeit über Wochen.
     Zu milde für unsere Frage: „A mit Bremse“ kann bestehen, nur weil A besteht. Zu streng für sehr kurze Vorwarnzeiten: Was ein
     Warner innerhalb eines Stücks weiß, weiß er auch im Zufallsmarkt.
  2. `verschiebung` (zählt mit): Kurse echt, Warner echt, aber alle Warner-Reihen der Gruppe gemeinsam um 1 Jahr oder mehr im Kreis
     verschoben. A verdient dabei genau so viel wie in echt, und der Warner warnt genau so oft und so lange, nur zur falschen Zeit. Das
     prüft die eigentliche Frage. Grenze: Warnungen dauern oft Monate. Von 1.000 Verschiebungen sind deshalb nur rund 20 bis 40
     wirklich verschieden, das p ist entsprechend grob.
  3. `vertauschung` (nur berichtet): die Warner-Reihen in Stücken von 2 Jahren vertauscht. Mehr verschiedene Fälle, dafür Nähte.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import accumulate

import numpy as np

from sim.suche import breite, quellen
from sim.suche.bausteine import KANDIDAT_A, gleitmittel, schwankung_je_jahr
from sim.suche.daten import SIEGEL_AB, Reihe, datum, kalender, tag
from sim.suche.welten import MAERKTE, VORLAUF, Korb, Welt, anleger_de, einzelmarkt, handel_einzeln
from sim.suche.zufall import Quelle


@dataclass(frozen=True)
class Gruppe:
    ab: str                      # erster Tag der Wertung
    namen: tuple                 # fertige Reihen


GRUPPEN = {
    "marktbreite": Gruppe(breite.AB, breite.NAMEN),
    "kreditklima": Gruppe("1987-02-02", ("aufschlag50", "aufschlag100", "aufschlag200", "anstieg", "kurve6", "kurve12", "kurve24")),
    "angstkurve": Gruppe("1990-08-01", ("angst1", "angst5", "vix126", "vixreal")),
}
VOR = "w:"                       # so heißen die fertigen Reihen in R
VORLAUF_TAGE = 500               # Kalendertage Kurse vor dem ersten Wertungstag (mehr als 300 Handelstage)
VIX3M_AB = "2006-07-17"
ERSATZ = (65.0, 0.29)            # 100 x VIX/VIX3M geschätzt aus 100 x VIX/63-Tage-Durchschnitt. Korrelation 2006 bis 2012: 0,79
JAHR = 252
STUECK_VERTAUSCHT = 2 * JAHR


# ---------------------------------------------------------------------------
# Rohdaten -> fertige Reihen (jeder Wert nutzt nur Werte bis zu seinem eigenen Tag)
def _roh(symbol: str, bis: int) -> tuple[np.ndarray, np.ndarray]:
    """(Tage, Werte) bis zum Tag `bis`. Ab 2021 nur, während das Siegel gerade offen ist."""
    if bis >= tag(SIEGEL_AB):
        from sim.suche import siegel
        if not siegel.offen():
            raise siegel.SiegelFehler(f"{symbol} ab 2021 ist versiegelt, genau wie die Kurse.")
    d = quellen.lies_forschung(symbol)["close"].dropna()
    d = d[d.index <= datum(bis)]
    return d.index.to_numpy().astype("datetime64[D]").astype(np.int64), d.to_numpy(float)


def _tiefster(x: np.ndarray, n: int) -> np.ndarray:
    """Kleinster der letzten n Werte, leer solange nicht alle n da sind."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).min(axis=1)
    return out


def _fertig(tage: np.ndarray, werte: dict[str, np.ndarray]) -> dict[str, Reihe]:
    return {VOR + n: Reihe(VOR + n, tage, x, x, np.ones(len(x))) for n, x in werte.items()}


def kredit(baa_t, baa, kurve_t, kurve) -> dict[str, Reihe]:
    x = {f"aufschlag{n}": 100 * (baa / gleitmittel(baa, n) - 1) for n in (50, 100, 200)}
    x["anstieg"] = 100 * (baa / _tiefster(baa, JAHR) - 1)
    j = np.searchsorted(kurve_t, baa_t, side="right") - 1                   # Zinskurve auf die Tage des Aufschlags (Kalender fast gleich)
    for m in (6, 12, 24):
        t = _tiefster(kurve, 21 * m)
        x[f"kurve{m}"] = np.where(j >= 0, t[np.maximum(j, 0)], np.nan) if len(t) else np.full(len(baa_t), np.nan)
    return _fertig(baa_t[1:], {n: v[:-1] for n, v in x.items()})            # bekannt erst am nächsten Beobachtungstag


def angst(t, vix, vix3m_t, vix3m, sp: Reihe) -> dict[str, Reihe]:
    d = np.full(len(t), np.nan)
    _, i, j = np.intersect1d(t, vix3m_t, return_indices=True)
    d[i] = 100 * vix[i] / vix3m[j]
    d = np.where(t < tag(VIX3M_AB), ERSATZ[0] + ERSATZ[1] * 100 * vix / gleitmittel(vix, 63), d)
    s = schwankung_je_jahr(sp.close, 20)
    k = np.searchsorted(sp.tage, t, side="right") - 1
    with np.errstate(invalid="ignore", divide="ignore"):
        real = 100 * vix / s[k] if len(t) else vix
    return _fertig(t, dict(angst1=d, angst5=gleitmittel(d, 5), vix126=100 * vix / gleitmittel(vix, 126), vixreal=real))


def berechne(gruppe: str, R: dict) -> dict[str, Reihe]:
    """Die fertigen Reihen aus Rohdaten bis zum letzten Tag des S&P 500 in R. Wer R kürzt, kürzt also auch die Rohdaten."""
    sp = R["sp500"]
    bis = int(sp.tage[-1])
    if gruppe == "marktbreite":
        t = breite.lade(sp.tage)
        return _fertig(t.tage, breite.kennzahlen(t.bewegung, t.da, t.mitglied))
    if gruppe == "kreditklima":
        return kredit(*_roh("FRED_BAA10Y", bis), *_roh("FRED_T10Y3M", bis))
    return angst(*_roh("^VIX", bis), *_roh("^VIX3M", bis), sp)


def dazu(gruppe: str, R: dict) -> dict:
    """R samt Warner-Reihen. Zufallsmärkte bringen ihre eigenen mit."""
    return R if VOR + GRUPPEN[gruppe].namen[0] in R else {**R, **berechne(gruppe, R)}


# ---------------------------------------------------------------------------
# Welten
def anheften(korb: Korb, gruppe: str, R: dict) -> Korb:
    w: Welt = korb.welt
    for n in GRUPPEN[gruppe].namen:
        r = R[VOR + n]
        w.warner[n] = (r.close, np.searchsorted(r.tage, w.tage, side="left") - 1)       # letzter Wert, der STRENG vor dem Handelstag bekannt war
    return korb


def gekuerzt(gruppe: str, R: dict) -> dict:
    """Die neun Märkte erst ab der Zeit, in der es den Warner gibt (plus Vorlauf für die Durchschnitte von A)."""
    out, von = dict(R), tag(GRUPPEN[gruppe].ab) - VORLAUF_TAGE
    for n, _ in MAERKTE:
        r = R[n]
        i = min(int(np.searchsorted(r.tage, von)), len(r.tage) - 1)
        out[n] = Reihe(r.name, r.tage[i:], r.handel[i:], r.close[i:], r.div[i:], r.info)
    return out


def maerkte(gruppe: str, R: dict) -> list[Korb]:
    """Die neun Aktienmärkte aus Familie A mit dem Warner aus den USA. Gewertet wird ab dem ersten Tag des Warners."""
    R, out = dazu(gruppe, gekuerzt(gruppe, R)), []
    for n, g in MAERKTE:
        w = einzelmarkt(R[n], g)
        w.start = min(max(VORLAUF, int(np.searchsorted(w.tage, tag(GRUPPEN[gruppe].ab)))), w.T - 1)
        out.append(anheften(Korb(w), gruppe, R))
    return out


def handel(gruppe: str, R: dict) -> Korb:
    """Wie A: nur SXRV.DE, Rest bar."""
    R = dazu(gruppe, R)
    return anheften(handel_einzeln(R, "nasdaq"), gruppe, R)


def nachbau(gruppe: str, R: dict) -> Korb:
    """Nasdaq in Euro aus Indexdaten, für die längste Zeit, die der Warner hergibt."""
    R = dazu(gruppe, R)
    return anheften(Korb(anleger_de(R), ohne=("sp500", "dax", "gold", "anleihen")), gruppe, R)


def raeume(kennzahlen: list[dict]) -> list[dict]:
    """Je Kennzahl zwei Räume: der Warner allein (bei Warnung raus) und als Bremse auf A (bei Warnung bleibt nichts oder die Hälfte)."""
    a, s = {b: {p: [w] for p, w in x.items()} for b, x in KANDIDAT_A.items()}, {"schwelle": {"punkte": [10]}}
    return [r for k in kennzahlen for r in ({"warner": k, **s}, {**a, "warner_bremse": {**k, "rest": [0, 50]}, **s})]


# ---------------------------------------------------------------------------
# Zufallsmärkte
class Zufallsstuecke(Quelle):
    """Kurse und Warner aus denselben 4- oder 12-Wochen-Stücken (Probe 1 im Kopf der Datei)."""

    def __init__(self, gruppe: str, R: dict, art: str):
        K = gekuerzt(gruppe, R)
        self.gruppe, bis = gruppe, int(R["sp500"].tage[-1])
        reihen = {n: K[n] for n, _ in MAERKTE}
        if gruppe == "marktbreite":
            t = breite.lade(R["sp500"].tage)
            ab = int(np.searchsorted(t.tage, K["sp500"].tage[0]))
            if not np.array_equal(t.tage[ab:], K["sp500"].tage):
                raise ValueError("Aktien und S&P 500 haben verschiedene Handelstage")
            self.bewegung, self.ok = t.bewegung[ab:], t.da[ab:] & t.mitglied[ab:]
            self.zahl = np.concatenate([np.zeros((1, self.ok.shape[1]), np.int32), np.cumsum(self.ok, axis=0, dtype=np.int32)])
        elif gruppe == "kreditklima":
            ab, self.rueck, self.stoss, self.anfang = tag(GRUPPEN[gruppe].ab) - 800, {}, {}, {}
            for n, s in (("roh:baa", "FRED_BAA10Y"), ("roh:kurve", "FRED_T10Y3M")):
                t, x = _roh(s, bis)
                x = np.log(x) if n == "roh:baa" else x                      # der Aufschlag ändert sich in Prozent, die Kurve in Punkten
                t, x = t[t >= ab], x[t >= ab]
                k, c = np.polyfit(x[:-1], np.diff(x), 1)                    # Schritt = c + k x Stand + Rest. -k = Rückkehr je Tag
                self.rueck[n], self.anfang[n] = (float(k), float(c)), float(x[0])
                self.stoss[n] = np.concatenate([[0.0], np.diff(x) - (c + k * x[:-1])])
                reihen[n] = Reihe(n, t, np.exp(x), np.exp(x), np.ones(len(x)))
        else:
            w = berechne(gruppe, R)
            self.fertig = {n: r.close for n, r in w.items()}
            t = next(iter(w.values())).tage
            gut = np.isfinite(np.stack(list(self.fertig.values()))).all(0)
            ab = int(np.argmax(gut))
            if not gut[ab:].all():
                raise ValueError("Lücke in den Kennzahlen der Angst-Kurve")
            self.fertig = {n: x[ab:] for n, x in self.fertig.items()}
            eins = np.exp(np.cumsum(np.full(len(t) - ab, 1e-9)))            # Platzhalter: von dieser Reihe zählen nur die Tage
            reihen["roh:angst"] = Reihe("roh:angst", t[ab:], eins, eins, np.ones(len(eins)))
        super().__init__(reihen, art, namen=list(reihen))

    def mische(self, rng) -> dict[str, Reihe]:
        quelle = self.ziehe(rng)
        wege = {n: self.weg(n, quelle) for n in self.namen}
        out, rest = {}, {}
        for n, _ in MAERKTE:
            out[n], rest[n] = self.baue(n, wege[n])
        return {**out, **getattr(self, "_" + self.gruppe)(rng, quelle, wege, rest)}

    def _marktbreite(self, rng, quelle, wege, rest) -> dict[str, Reihe]:
        """Jede Aktie ist ein Platz. In jedem Stück bekommt sie ihre eigenen Bewegungen, wenn sie dort die ganze Zeit Mitglied war und
        Kurse hat, sonst die eines zufälligen Mitglieds. So gibt es immer gleich viele Plätze und nur Bewegungen echter Mitglieder."""
        t, idx, plus, f, block = wege["sp500"]
        tage = self.x["sp500"]["tage"]
        a, b = np.searchsorted(tage, quelle), np.searchsorted(tage, quelle + self.block)
        gut = self.zahl[b] - self.zahl[a] == (b - a)[:, None]
        N = gut.shape[1]
        platz = np.tile(np.arange(N), (len(quelle), 1))
        for i, g in enumerate(gut):
            da = np.flatnonzero(g)
            platz[i, ~g] = da[rng.integers(len(da), size=N - len(da))]
        x = self.bewegung[idx[:, None], platz[block]].astype(np.float64)
        if f is not None:
            x *= f[:, None]
        x += (plus + rest["sp500"])[:, None]                                # derselbe Ausgleich wie beim Index
        x[0] = 0.0
        da = np.ones(x.shape, bool)
        da[0] = False
        return _fertig(t, breite.kennzahlen(x, da, np.ones(x.shape, bool)))

    def _kreditklima(self, rng, quelle, wege, rest) -> dict[str, Reihe]:
        x = []
        for n in ("roh:baa", "roh:kurve"):
            t, idx, _, f, _ = wege[n]
            k, c = self.rueck[n]
            s = self.stoss[n][idx] if f is None else self.stoss[n][idx] * f
            x += [t, np.fromiter(accumulate(s[1:].tolist(), lambda y, e: y + c + k * y + e, initial=self.anfang[n]), float, len(s))]
        return kredit(x[0], np.exp(x[1]), x[2], x[3])

    def _angstkurve(self, rng, quelle, wege, rest) -> dict[str, Reihe]:
        t, idx, *_ = wege["roh:angst"]
        return {n: Reihe(n, t, x[idx], x[idx], np.ones(len(t))) for n, x in self.fertig.items()}


class Verschoben:
    """Kurse und Warner echt, nur der Zeitbezug ist falsch (Proben 2 und 3 im Kopf der Datei)."""

    def __init__(self, gruppe: str, R: dict, art: str):
        self.R, self.art = dazu(gruppe, gekuerzt(gruppe, R)), art
        self.namen = [VOR + n for n in GRUPPEN[gruppe].namen]
        gut = np.isfinite(np.stack([self.R[n].close for n in self.namen])).all(0)
        self.ab = int(np.argmax(gut))
        if not gut[self.ab:].all():
            raise ValueError(f"Lücke in den Warner-Reihen von {gruppe}")
        self.n = len(gut) - self.ab

    def ordnung(self, rng) -> np.ndarray:
        """Welcher echte Tag steht an welcher Stelle?"""
        nr = np.arange(self.n)
        if self.art == "verschiebung":
            return np.roll(nr, JAHR + int(rng.integers(self.n - 2 * JAHR + 1)))
        nr = np.roll(nr, int(rng.integers(STUECK_VERTAUSCHT)))
        teile = np.split(nr, range(STUECK_VERTAUSCHT, self.n, STUECK_VERTAUSCHT))
        return np.concatenate([teile[i] for i in rng.permutation(len(teile))])

    def mische(self, rng) -> dict[str, Reihe]:
        nr, out = self.ordnung(rng), dict(self.R)
        for n in self.namen:
            r = self.R[n]
            x = np.concatenate([np.full(self.ab, np.nan), r.close[self.ab:][nr]])
            out[n] = Reihe(n, r.tage, x, x, r.div)
        return out


def quelle(gruppe: str, R: dict, art: str):
    return (Zufallsstuecke if art in ("zufall", "zusatzprobe") else Verschoben)(gruppe, R, art)


# ---------------------------------------------------------------------------
def anteil_warnung(gruppe: str, R: dict, art: str, grenze: float, laenge="", von: str | None = None, bis: str = "2020-12-31") -> float:
    """An wie viel Prozent der Tage warnt eine Regel? Nur zur Beschreibung."""
    from sim.suche.bausteine import WARNT_WENN
    r = dazu(gruppe, R)[f"{VOR}{art}{laenge}"]
    k = kalender(r.tage)
    x = r.close[(k >= (von or GRUPPEN[gruppe].ab)) & (k <= bis)]
    return 100 * float((x > grenze if WARNT_WENN[art] == "über" else x < grenze).mean())


def bereit(gruppe: str) -> None:
    """Vor dem Öffnen des Siegels: Gibt es die Rohdaten ab 2021? Sonst bräche die eine erlaubte Rechnung mittendrin ab.
    Schaut nur auf den letzten Tag der Dateien, nie auf Werte."""
    from sim.suche.siegel import SiegelFehler
    if gruppe == "marktbreite":
        raise SiegelFehler("marktbreite: Die Kurse der früheren S&P-500-Mitglieder ab 2021 sind noch nicht geholt (breite.py). Erst holen, dann öffnen.")
    ende = quellen.lies_forschung("^NDX").index[-1]
    for s in ("FRED_BAA10Y", "FRED_T10Y3M") if gruppe == "kreditklima" else ("^VIX", "^VIX3M"):
        letzter = quellen.lies_forschung(s).index[-1]
        if (ende - letzter).days > 7:
            raise SiegelFehler(f"{s} endet schon am {letzter.date()}, die Kurse erst am {ende.date()}.")
