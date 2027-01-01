"""Suche 11: Dollar-Absicherung. Wird Kandidat A besser, wenn er bei steigendem Euro in den abgesicherten Nasdaq-100-ETF wechselt?

  python -m sim.suche.runde11 eichen      Schritt 1: Könnte ein guter Fund die Proben überhaupt bestehen? Erfundene Wechselkurse, keine echte Variante
  python -m sim.suche.runde11 lernen      Schritt 2: die 20 echten Varianten bis 2012
  python -m sim.suche.runde11 pruefen     Schritt 3: 2013–2020 mit dem ETF und die lange Zeit bis 2020, alle Proben
  python -m sim.suche.runde11 nachtrag    Für den Bericht, entscheidet nichts: Was brächte die Regel, wenn der Dollar wirklich so stark in Trends liefe? Und was sagen
                                          die Proben zu jedem Zeitraum für sich?
  python -m sim.suche.runde11 text        Tabellen für den Bericht (runde11_text.py)

Varianten, Proben und „besser als A“ stehen in gemeinsam/wissen/taktik-suche-11.md und waren angemeldet, bevor hier gerechnet wurde. Jeder
Schritt läuft erst, wenn der davor gespeichert ist. Alles endet am 2020-12-31.

Kandidat A entscheidet wie immer, WIE VIEL Nasdaq-100 im Depot liegt. Neu ist nur, in welchem von zwei ETFs: im normalen (er macht jede
Bewegung des Dollars mit) oder im abgesicherten (er macht sie nicht mit, dafür kostet oder bringt er den Zinsunterschied, siehe waehrung.py).
"""
from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from sim.suche import daten, protokoll, pruefung, rechner, waehrung, zufall, zukunft
from sim.suche.bausteine import BAUSTEINE, KANDIDAT_A, TAGE_JE_MONAT, gewichte, registriere
from sim.suche.daten import Reihe
from sim.suche.runde10 import _kurz, anteil
from sim.suche.vergleich import A, auftraege, handelszeit
from sim.suche.welten import Korb, Welt, mehrmarkt

FAMILIE = "dollar_absicherung"
IM_PROTOKOLL = "Dollar-Absicherung (Zusatz zu A)"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
LERNEN_BIS, ENDE = "2012-12-31", "2020-12-31"
KURS_AB = "1971-02-01"                        # ab hier sind beide Zinsen bekannt
FREI_AB = "1973-04-01"                        # ab hier schwankt der Dollarkurs frei, davor galten feste Kurse mit wenigen Sprüngen
SAAT, WELTEN, VERSCHIEBUNGEN = 11, 5000, 2000
ERFUNDENE, KLEINE_PROBE = 1000, 300           # Eichung: erfundene Dollarkurse je Stärke, und wie oft in jedem davon verschoben wird
JAHR = 252                                    # Kurse je Jahr


# ---------------------------------------------------------------------------
# 1 Zwei Welten mit je zwei Anlagen: „nasdaq“ (normal) und „abgesichert“
def dollar_je_euro(R: dict) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Name -> (Tage, Kurs), nach oben heißt: Der Euro steigt. kassa: der amtliche Kurs (Frankfurt 13 Uhr, seit 1999 EZB 14:15 Uhr).
    zins: derselbe Kurs, dazu jeden Tag Zinsunterschied und Aufschlag. So liefe der abgesicherte ETF gegen den normalen."""
    fx = R["eur_je_usd"]
    i = int(np.searchsorted(fx.tage, daten.tag(KURS_AB)))
    t, k = fx.tage[i:], np.divide(1.0, fx.close[i:])
    return {"kassa": (t, k), "zins": (t, np.multiply(k, np.cumprod(waehrung.zins_faktor(t, R))))}


def _mit_kurs(w: Welt, kurse: dict) -> Korb:
    """Nur die ersten zwei Anlagen behalten und die Wechselkurse anheften: zu jedem Handelstag der letzte Kurs, der STRENG davor liegt."""
    w = Welt(w.name, w.gruppe, w.tage, w.rollen[:2], w.klassen[:2], w.on[:, :2], w.idt[:, :2], w.wert[:, :2], w.sig[:2], w.start)
    w.kurse, w.warner = kurse, {n: (k, np.searchsorted(t, w.tage, side="left") - 1) for n, (t, k) in kurse.items()}
    return Korb(w)


def nachbau(R: dict, zweite: Reihe | None = None, fx2: Reihe | None = None) -> Korb:
    """Nasdaq in DM und Euro ab 1971. Die anderen Anlagen sind nur dabei, damit es genau dieselben Handelstage sind wie in den Suchen davor.
    zweite: was statt des abgesicherten Nasdaq danebenliegt (fx2 = Umrechnung in Euro), nur für die Zusatzfragen im Bericht."""
    fx, na = R["eur_je_usd"], R["nasdaq"]
    return _mit_kurs(mehrmarkt("DE", "Korb in Euro", [
        ("nasdaq", "aktie", na, fx, na), ("abgesichert", "aktie", waehrung.abgesichert(na, R) if zweite is None else zweite, fx2, na), ("sp500", "aktie", R["sp500"], fx, None),
        ("dax", "aktie", R["dax"], None, None), ("gold", "gold", R["gold"], None, None), ("anleihen", "anleihe", R["anleihen"], fx, None)], "1971-02-05"), dollar_je_euro(R))


def etf(R: dict, zweite: Reihe | None = None) -> Korb:
    """Der echte ETF SXRV.DE, daneben derselbe ETF ohne Dollar. Den echten abgesicherten gibt es erst seit September 2018 (zweite: siehe nachbau)."""
    x = R["SXRV.DE"]
    zweite = waehrung.abgesichert(x, R, R["eur_je_usd"]) if zweite is None else zweite
    return _mit_kurs(mehrmarkt("ETF nasdaq", "Euro-ETF", [("nasdaq", "aktie", x, None, R["nasdaq"]), ("abgesichert", "aktie", zweite, None, R["nasdaq"])],
                               daten.datum(max(zweite.tage[0], daten.tag("2010-11-02"))), start=1), dollar_je_euro(R))


# ---------------------------------------------------------------------------
# 2 Baustein und Varianten
def signal(k: np.ndarray, art: str, n: int) -> np.ndarray:
    """An oder aus. durchschnitt: Liegt der Kurs über dem Mittel der letzten n Kurse? rueckblick: Ist er höher als vor n Monaten?
    k: Dollar je Euro, Zeile = Tag, gern viele Welten nebeneinander. Jeder Wert nutzt nur Kurse bis zu seinem eigenen Tag. Solange die
    Vorgeschichte nicht reicht: aus."""
    an = np.zeros(k.shape, bool)
    if art == "durchschnitt":
        summe = np.cumsum(k, axis=0)
        vor = np.concatenate([np.zeros((1, *k.shape[1:])), summe[:-n]])
        an[n - 1:] = k[n - 1:] > np.subtract(summe[n - 1:], vor) / n
    elif art == "rueckblick":
        an[TAGE_JE_MONAT * n:] = k[TAGE_JE_MONAT * n:] > k[:-TAGE_JE_MONAT * n]
    else:
        raise ValueError(art)
    return an


def anteile(k: np.ndarray, p: dict, merk: dict | None = None) -> np.ndarray:
    """Welcher Teil der Position gehört in den abgesicherten ETF? Der Anteil der Signale, die an sind. merk: Zwischenspeicher für dieselben Kurse."""
    if p["art"] == "fest":
        return np.full(k.shape, float(p["anteil"]))
    merk = {} if merk is None else merk
    for n in p["laengen"]:
        if (p["art"], n) not in merk:
            merk[p["art"], n] = signal(k, p["art"], n)
    return sum(merk[p["art"], n].astype(float) for n in p["laengen"]) / len(p["laengen"])


def anteil_je_tag(p: dict, korb: Korb) -> np.ndarray:
    """Abgesicherter Anteil an jedem Handelstag."""
    w = korb.welt
    k, karte = w.warner[p.get("kurs", "kassa")]
    return w.merke(("absicherung", tuple(sorted(p.items()))), lambda: np.where(karte >= 0, anteile(k, p)[np.maximum(karte, 0)], 0.0))


def _absicherung(W, p, korb):
    """Die Position von A auf beide ETFs verteilen."""
    h, k, s = anteil_je_tag(p, korb), korb.kern, korb.rolle("abgesichert")
    W[:, s] = W[:, k] * h
    W[:, k] *= 1 - h
    return W


if "absicherung" not in BAUSTEINE:
    registriere("absicherung", 3, _absicherung, lambda p: len(p.get("laengen", ())))
    BAUSTEINE["absicherung"]["alle"] = True                      # nutzt beide ETFs, wichtig für den Vergleich mit der festen Mischung


def _v(kurs: str, art: str, *laengen) -> dict:
    return {**A, "absicherung": {"kurs": kurs, "art": art, "laengen": tuple(laengen)}}


DRITTEL = (50, 150, 200)
VARIANTEN = [_v(k, *x) for k in ("kassa", "zins") for x in [("durchschnitt", *DRITTEL)] + [("durchschnitt", n) for n in (50, 100, 150, 200, 250)]
             + [("rueckblick", m) for m in (3, 6, 12)] + [("rueckblick", 3, 6, 12)]]
KANDIDAT = VARIANTEN[0]
FEST = {"immer abgesichert": {**A, "absicherung": {"art": "fest", "anteil": 1.0}}, "immer zur Hälfte": {**A, "absicherung": {"art": "fest", "anteil": 0.5}}}
STUFEN = {"durchschnitt": {(50,): [(100,)], (100,): [(50,), (150,)], (150,): [(100,), (200,)], (200,): [(150,), (250,)], (250,): [(200,)], DRITTEL: [(50, 100, 150), (100, 150, 200)]},
          "rueckblick": {(3,): [(6,)], (6,): [(3,), (12,)], (12,): [(6,)], (3, 6, 12): [(1, 3, 12), (6, 9, 12)]}}


def nachbarn(taktik: dict) -> list[dict]:
    """Für das Gate: die acht Nachbarn von A, dazu die Längen der Absicherung einen Schritt weiter und dieselbe Regel auf dem anderen Kurs."""
    out = [{**taktik, "trend": {"laengen": x}} for x in ((50, 100, 150), (100, 150, 200))]
    out += [{**taktik, "schwankung": {**taktik["schwankung"], k: x}} for k, y in (("fenster", (10, 40)), ("ziel", (15, 25))) for x in y]
    out += [{**taktik, "schwelle": {"punkte": x}} for x in (5, 20)]
    p = taktik.get("absicherung", {"art": "fest"})
    if p["art"] == "fest":
        return out
    return out + [{**taktik, "absicherung": {**p, "laengen": x}} for x in STUFEN[p["art"]][p["laengen"]]] + [{**taktik, "absicherung": {**p, "kurs": "zins" if p["kurs"] == "kassa" else "kassa"}}]


# ---------------------------------------------------------------------------
# 3 Schneller Rechner: viele Dollarkurse und viele Anteile auf einmal
ZWOELFTEL = 12                                # Anteile werden als ganze Zwölftel gespeichert (Drittel und Hälften gehen auf), das spart Speicher
SCHNITTE = ("1995-01-01", "2013-01-01")       # Abschnitte, für die der Vorsprung getrennt gemessen wird


@dataclass
class Buehne:
    """Ein Zeitraum zum Rechnen, zerlegt in Nasdaq, Zins und Dollar. Alle Felder gelten je Handelstag.
    usd     Faktor vom letzten Schluss bis zum Handelskurs, in Dollar           idt      Faktor vom Handelskurs bis zum Schluss
    zins    was Absichern seit dem Handelstag davor brachte oder kostete         soll     Zielanteil von A
    heute, gestern   Nummer des Dollarkurses von diesem Tag und vom Handelstag davor (zum Abrechnen)
    wissen  Nummer des letzten Dollarkurses, der STRENG vor diesem Tag liegt (zum Entscheiden)"""
    name: str
    korb: Korb
    s: slice
    usd: np.ndarray
    idt: np.ndarray
    zins: np.ndarray
    soll: np.ndarray
    heute: np.ndarray
    gestern: np.ndarray
    wissen: np.ndarray

    @property
    def tage(self):
        return self.korb.welt.tage[self.s]

    @property
    def jahre(self):
        return (self.tage[-1] - self.tage[0]) / 365.25


def buehne(k: Korb, von=None, bis=ENDE, name: str | None = None) -> Buehne:
    w, (t, x) = k.welt, k.welt.kurse["kassa"]
    s = rechner.zeitraum(w.tage, von or daten.datum(w.tage[w.start]), bis)
    heute = np.searchsorted(t, w.tage, side="right") - 1
    gestern = np.concatenate([heute[:1], heute[:-1]])
    usd = w.on[:, 0] * x[heute] / x[gestern]                                    # Euro je Dollar ist der Kehrwert von x
    return Buehne(name or w.name, k, s, usd[s], w.idt[s, 0], (w.on[:, 1] / usd)[s], gewichte(A, k)[s, 0], heute[s], gestern[s], w.warner["kassa"][1][s])


def buehnen(R: dict, bis=ENDE) -> tuple[Buehne, Buehne]:
    """Die zwei Zeiträume aus „besser als A“: der ETF 2013–2020 und die lange Zeit bis 2020."""
    return buehne(etf(R), pruefung.PRUEFEN[0], bis, "ETF 2013–2020"), buehne(nachbau(R), None, bis, "Nasdaq in Euro 1972–2020")


def rechne(b: Buehne, h: np.ndarray, lk: np.ndarray, soll: np.ndarray | None = None, schwelle=0.10, kosten=rechner.KOSTEN) -> dict:
    """Viele Konten auf einmal, Tag für Tag dieselbe Rechnung wie rechner.lauf mit zwei Anlagen (test_suche11.py vergleicht beide).
    h          abgesicherter Anteil in Zwölfteln (Handelstag, Welt, Variante)
    lk         Logarithmus von „Dollar je Euro“ (Kurstag, Welt)
    soll       Zielanteil (Handelstag,) oder (Handelstag, Variante), leer = A. Leere Felder: an diesem Tag keine Entscheidung
    schwelle, kosten   eine Zahl oder eine je Variante
    Ergebnis: Felder (Welt, Variante), jahresende (Jahr, Welt, Variante), summe und quadrat der Tageserträge (Abschnitt, Welt, Variante)."""
    T, W, V = h.shape
    soll = b.soll if soll is None else soll
    soll = np.broadcast_to(soll[:, None] if soll.ndim == 1 else soll, (T, V))
    dollar = np.exp(np.subtract(lk[b.gestern], lk[b.heute]))                     # Faktor für „Euro je Dollar“ seit dem Handelstag davor
    usd, zins, idt = b.usd, b.zins, b.idt
    c2, tor = np.broadcast_to(np.asarray(kosten, float) / 200, (V,)), np.broadcast_to(np.asarray(schwelle, float), (V,))
    N, S, bar, vorher, hoch, dd = np.zeros((W, V)), np.zeros((W, V)), np.ones((W, V)), np.ones((W, V)), np.ones((W, V)), np.zeros((W, V))
    verkaeufe, orders, ende = np.zeros((W, V), np.int32), np.zeros((W, V), np.int32), []
    jahr, teil = daten.kalender(b.tage).year.to_numpy(), np.searchsorted([daten.tag(x) for x in SCHNITTE], b.tage, side="right")
    summe, quadrat = np.zeros((len(SCHNITTE) + 1, W, V)), np.zeros((len(SCHNITTE) + 1, W, V))
    with np.errstate(invalid="ignore"):
        for t in range(T):
            N *= usd[t] * dollar[t][:, None]
            S *= usd[t] * zins[t]
            G = bar + N + S
            x = h[t] / ZWOELFTEL
            zs = soll[t] * x
            zn = soll[t] * (1 - x)
            dn, ds, grenze = zn * G - N, zs * G - S, tor * G
            dn = np.where((np.abs(dn) > grenze) | ((zn == 0) & (N > 0)), dn, 0.0)
            ds = np.where((np.abs(ds) > grenze) | ((zs == 0) & (S > 0)), ds, 0.0)
            wn, ws = np.minimum(dn, 0.0), np.minimum(ds, 0.0)                    # zuerst verkaufen ...
            bar -= (wn + ws) * (1 - c2)
            kn, ks = np.maximum(dn, 0.0), np.maximum(ds, 0.0)                    # ... dann kaufen, nie mehr als Geld da ist
            bedarf = (kn + ks) * (1 + c2)
            f = np.where(bedarf > bar, np.maximum(bar, 0.0) / np.where(bedarf > 0, bedarf, 1.0), 1.0)
            kn *= f
            ks *= f
            bar -= bedarf * f
            N += wn + kn
            S += ws + ks
            rest = rechner.REST * G
            verkaeufe += (wn < -rest).astype(np.int32) + (ws < -rest)
            orders += (np.abs(wn + kn) > rest).astype(np.int32) + (np.abs(ws + ks) > rest)
            N *= idt[t]
            S *= idt[t]
            E = bar + N + S
            r = E / vorher - 1
            summe[teil[t]] += r
            quadrat[teil[t]] += r * r
            np.maximum(hoch, E, out=hoch)
            np.maximum(dd, 1 - E / hoch, out=dd)
            vorher = E
            if t == T - 1 or jahr[t + 1] != jahr[t]:
                ende.append(E)
    return dict(stand=E, dd=dd, calmar=(E ** (1 / b.jahre) - 1) / np.maximum(dd, 1e-9), jahresende=np.stack(ende), verkaeufe=verkaeufe, orders=orders,
                summe=summe, quadrat=quadrat, tage=np.bincount(teil, minlength=len(SCHNITTE) + 1))


def zu_a(calmar: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Calmar geteilt durch den von A. a: Calmar von A je Welt (Welt, 1)."""
    return 1 + (calmar - a) / np.abs(a)


def vorsprung(x: dict, teile, a: int) -> np.ndarray:
    """Punkte im Monat mehr als A (Spalte a), wenn beide gleich stark schwanken, über die genannten Abschnitte zusammen."""
    n = x["tage"][list(teile)].sum()
    m = x["summe"][list(teile)].sum(0) / n
    s = np.sqrt(np.maximum(x["quadrat"][list(teile)].sum(0) / n - m * m, 1e-18))
    return 2100 * (m * s[:, [a]] / s - m[:, [a]])


def ueber_alles(kurz: dict, lang: dict, a: int) -> np.ndarray:
    """Vorsprung vor A über alle Tage zusammen: 1972–2012 im Nachbau, 2013–2020 im ETF."""
    return vorsprung({k: np.concatenate([lang[k][:2], kurz[k][2:]]) for k in ("summe", "quadrat", "tage")}, (0, 1, 2), a)


MASSE = ("calmar", "vorsprung", "gesamt")


def werte(kurz: dict, lang: dict, a: int) -> dict[str, np.ndarray]:
    """Die drei Maße der Proben (Welt, Variante), jedes über beide Zeiträume.
    calmar     Calmar geteilt durch den von A, der schlechtere aus 2013–2020 und 1972–2020
    vorsprung  Vorsprung vor A, der schlechtere aus 2013–2020 (ETF) und 1972–2012 (Nachbau)
    gesamt     Vorsprung vor A über alle Tage zusammen, 1972–2012 im Nachbau und 2013–2020 im ETF, jeder Tag zählt gleich. Er zählt nur, wenn er in beiden
               Zeiträumen über null liegt, sonst gilt der schlechtere der zwei"""
    c = np.minimum(*(zu_a(x["calmar"], x["calmar"][:, [a]]) for x in (kurz, lang)))
    v = np.minimum(vorsprung(kurz, (2,), a), vorsprung(lang, (0, 1), a))
    return dict(calmar=c, vorsprung=v, gesamt=np.where(v > 0, ueber_alles(kurz, lang, a), v))


# ---------------------------------------------------------------------------
# 4 Dollarkurse ohne lange Trends (Probe 2) und mit eingebauten Trends (Eichung)
class OhneTrend:
    """Die tägliche Änderung des Dollarkurses = b mal Nasdaq (gleicher Tag und Tag davor, b je Kalenderjahr) + Rest. Nur der Rest wird in Stücken neu
    gewürfelt, mit der Maschine aus zufall.py: art „zufall“ = 4 Wochen mit Streckung, „zusatzprobe“ = 12 Wochen ohne. Mittelwert und Schwankung des Rests
    bleiben genau gleich. Bis März 1973 gilt in jeder Welt der echte Verlauf: Damals waren die Kurse fest, und ein Sprung aus dieser Zeit sähe woanders,
    auf die übliche Schwankung gestreckt, aus wie 20 % an einem Tag."""

    def __init__(self, R: dict, art: str = "zufall"):
        self.tage, k = dollar_je_euro(R)["kassa"]
        self.lk = np.log(k)
        self.zins = np.log(np.cumprod(waehrung.zins_faktor(self.tage, R)))       # macht aus dem Kassakurs den Kurs mit Zins
        na = np.log(daten._asof(self.tage, R["nasdaq"].tage, R["nasdaq"].close))
        na = np.where(np.isfinite(na), na, np.log(R["nasdaq"].close[0]))         # der Index beginnt ein paar Tage nach den Zinsen
        gleich, davor, r = np.diff(na), np.concatenate([[0.0], np.diff(na)[:-1]]), np.diff(self.lk)
        jahr, self.mit_nasdaq = daten.kalender(self.tage[1:]).year.to_numpy(), np.zeros(len(r))
        for j in np.unique(jahr):
            i = np.flatnonzero(jahr == j)
            b = np.linalg.lstsq(np.stack([np.ones(len(i)), gleich[i], davor[i]], 1), r[i], rcond=None)[0]
            self.mit_nasdaq[i] = b[1] * gleich[i] + b[2] * davor[i]
        self.rest, self.frei = np.subtract(r, self.mit_nasdaq), int(np.searchsorted(self.tage, daten.tag(FREI_AB)))
        x = np.exp(np.concatenate([[0.0], np.cumsum(self.rest[self.frei:])]))
        self.quelle = zufall.Quelle({"rest": Reihe("rest", self.tage[self.frei:], x, x, np.ones(len(x)))}, art, namen=("rest",))
        self.nummer = zufall.NUMMER[art]

    def welten(self, nummern, trend: np.ndarray | None = None) -> np.ndarray:
        """Logarithmus von „Dollar je Euro“ (Kurstag, Welt). Gleiche Nummer = gleiche Welt. trend: zusätzliche Änderung je Kurstag."""
        out = np.empty((len(self.tage), len(nummern)))
        for j, i in enumerate(nummern):
            x = self.quelle.mische(np.random.default_rng([SAAT, int(i), self.nummer]))["rest"]
            stand = np.log(daten._asof(self.tage[self.frei:], x.tage, x.close))
            neu = np.diff(np.where(np.isfinite(stand), stand, np.log(x.close[0])))      # vor dem ersten gewürfelten Tag steht der Rest still
            echt = self.rest[self.frei:]
            neu = (neu - neu.mean()) * (echt.std() / neu.std()) + echt.mean()
            out[:, j] = self.lk[0] + np.concatenate([[0.0], np.cumsum(np.add(np.concatenate([self.rest[:self.frei], neu]), self.mit_nasdaq))])
        return out if trend is None else np.add(out, np.cumsum(trend, axis=0))


def alle_anteile(lk: np.ndarray, zins: np.ndarray, varianten: list[dict]) -> np.ndarray:
    """Anteile aller Varianten in Zwölfteln (Kurstag, Welt, Variante)."""
    kurse = {"kassa": np.exp(lk), "zins": np.exp(np.add(lk, zins[:, None]))}
    merk, out = {n: {} for n in kurse}, np.zeros((*lk.shape, len(varianten)), np.uint8)
    for v, x in enumerate(varianten):
        p = x.get("absicherung", {"art": "fest", "anteil": 0.0})                 # ohne Baustein: A selbst
        n = p.get("kurs", "kassa")
        out[:, :, v] = np.rint(ZWOELFTEL * anteile(kurse[n], p, merk[n]))
    return out


def phasen(tage: int, laenge: float, rng) -> np.ndarray:
    """+1, solange der Euro steigen soll, -1, solange er fallen soll. Jede Phase dauert im Mittel `laenge` Kurse, mindestens ein Drittel, höchstens fünf Drittel davon."""
    out, v, i = np.empty(tage), (1.0 if rng.random() < 0.5 else -1.0), -int(rng.integers(0, int(laenge)))
    while i < tage:
        d = int(round(laenge * rng.uniform(1 / 3, 5 / 3)))
        out[max(i, 0):max(i + d, 0)] = v
        i, v = i + d, -v
    return out


# ---------------------------------------------------------------------------
# 5 Die zwei Proben
MIT_A = VARIANTEN + [A]                       # A steht immer in der letzten Spalte
VOR = JAHR                                    # so viele Kurse braucht das längste Signal


def ohne_trend(R: dict, art: str, n: int = WELTEN, paket: int = 100, sag=print, messen=werte) -> dict[str, np.ndarray]:
    """Probe 2: die drei Maße aller 20 Varianten in n Welten ohne lange Trends, je (Welt, Variante). messen: andere Maße, nur für den Nachtrag."""
    o, bb, teile = OhneTrend(R, art), buehnen(R), []
    for i in range(0, n, paket):
        lk = o.welten(range(i, min(i + paket, n)))
        h = alle_anteile(lk, o.zins, MIT_A)
        teile.append(messen(*(rechne(b, h[b.wissen], lk) for b in bb), a=len(VARIANTEN)))
        sag(f"{art}: {min(i + paket, n)} von {n}")
    return {m: np.concatenate([x[m] for x in teile])[:, :-1].astype(np.float32) for m in teile[0]}


def verschieben(tage: int, rng, n: int) -> np.ndarray:
    """n Verschiebungen im Kreis, jede mindestens ein Jahr weit weg vom echten Platz, in beide Richtungen."""
    return rng.integers(JAHR, tage - VOR - JAHR + 1, n)


def falsche_zeit(h: np.ndarray, lk: np.ndarray, bb, um: np.ndarray, messen=werte) -> dict[str, np.ndarray]:
    """Probe 1: dieselben Muster zur falschen Zeit, Kurse bleiben. h: Anteile (Kurstag, Muster), lk: (Kurstag, 1). Ergebnis je (Verschiebung, Muster)."""
    x = []
    for b in bb:
        wo = VOR + (b.wissen[:, None] - VOR - um[None]) % (len(h) - VOR)
        x.append(rechne(b, np.concatenate([h[wo], np.zeros((*wo.shape, 1), np.uint8)], 2), np.repeat(lk, len(um), 1)))
    return {m: y[:, :-1] for m, y in messen(*x, a=h.shape[1]).items()}


# ---------------------------------------------------------------------------
# 6 Eichung: Könnte ein guter Fund bestehen?
# Name -> (Sharpe-Zahl der Regel samt Sockel, mittlere Länge einer Phase in Kursen). Der Sockel: Auch ohne lange Trends erreicht die Regel rund 0,24, weil die 4-Wochen-Stücke
# Trends innerhalb eines Monats behalten. „Halb so stark wie in der Literatur“ (0,2) lässt sich also gar nicht einbauen, dafür gibt es 0,6
STAERKEN = {"ohne lange Trends": (0.0, 252), "anderthalbmal so stark": (0.6, 252), "wie in der Literatur": (0.4, 252), "doppelt so stark": (0.8, 252),
            "wie in der Literatur, Phasen 6 Monate": (0.4, 126), "wie in der Literatur, Phasen 2 Jahre": (0.4, 504)}
TREFFER = (0.6, 0.75, 1.0)
LITERATUR, QUARTAL = "wie in der Literatur", 63
GRENZE_1, GRENZE_2 = 0.05, {"zufall": 0.01, "zusatzprobe": 0.05}
CORONA = ("2020-02-01", "2020-04-30")


def _halten_spalten(tage: np.ndarray) -> np.ndarray:
    """Zielanteile für „Halten“: einmal kaufen und liegen lassen. Die dritte Spalte ist die Mischung, sie wird am ersten Handelstag jedes Jahres angeglichen."""
    j, x = daten.kalender(tage).year.to_numpy(), np.full((len(tage), 3), np.nan)
    x[0] = 1.0
    x[np.flatnonzero(j[1:] != j[:-1]) + 1, 2] = 1.0
    return x


def spalten(b: Buehne, mit_gates: bool) -> tuple[list[int], np.ndarray, np.ndarray, np.ndarray]:
    """Was neben den Varianten und A noch gerechnet wird, alles für EINE Regel: doppelte Kosten, halber Einsatz, beides auch für A, dazu für die Gates die acht
    Nachbarn von A und dreimal Halten. Ergebnis: (welcher Anteil, Soll je Tag, Schwelle, Kosten). Anteil: 0 = die Regel, 1 = A (nie), 2 = immer, 3 = halb."""
    a, k = b.soll, rechner.KOSTEN
    plan = [(0, a, 0.1, 2 * k), (1, a, 0.1, 2 * k), (0, a / 2, 0.05, k), (1, a / 2, 0.05, k)]
    if mit_gates:
        plan += [(0, gewichte({x: y for x, y in q.items() if x != "absicherung"}, b.korb)[b.s, 0], q["schwelle"]["punkte"] / 100, k) for q in nachbarn(A)]
        x = _halten_spalten(b.tage)
        plan += [(1, x[:, 0], 0.0, k), (2, x[:, 1], 0.0, k), (3, x[:, 2], 0.0, k)]
    return [q[0] for q in plan], np.stack([q[1] for q in plan], 1), np.array([q[2] for q in plan]), np.array([q[3] for q in plan])


def bedingungen(h: np.ndarray, lk: np.ndarray, bb, fremde: np.ndarray | None = None) -> tuple[dict, dict]:
    """Alles außer den Proben. h: Anteile (Kurstag, Welt, Variante), die erste Variante ist der Kandidat, die letzte A. fremde: Anteile seiner Nachbarn
    bei der Absicherung (Kurstag, Welt, Nachbar). Ergebnis: Bedingung -> ja oder nein je Welt, dazu die Maße und der Calmar zu A je Zeitraum."""
    V, x = h.shape[2], []
    for i, b in enumerate(bb):
        welche, soll, tor, kosten = spalten(b, i == 0)
        neben = np.stack([h[:, :, 0], np.zeros_like(h[:, :, 0]), np.full_like(h[:, :, 0], 12), np.full_like(h[:, :, 0], 6)], 2)[:, :, welche]
        alle, n = [h, neben], 0 if fremde is None or i else fremde.shape[2]
        if n:
            alle.append(fremde)
        voll = np.repeat(b.soll[:, None], V, 1), np.repeat(b.soll[:, None], n, 1)
        x.append(rechne(b, np.concatenate([y[b.wissen] for y in alle], 2), lk, np.concatenate([voll[0], soll, voll[1]], 1),
                        np.concatenate([np.full(V, 0.1), tor, np.full(n, 0.1)]), np.concatenate([np.full(V, rechner.KOSTEN), kosten, np.full(n, rechner.KOSTEN)])))
    etf_, lang = x
    w = werte(*({**y, **{k: y[k][..., :V] for k in ("calmar", "summe", "quadrat")}} for y in x), V - 1)
    zwei = np.stack([zu_a(y["calmar"][:, :V - 1], y["calmar"][:, [V - 1]]) for y in x])                    # Calmar zu A: ETF, lange Zeit
    c, halten = etf_["calmar"], etf_["calmar"][:, V + 12:V + 15].max(1)
    stand = np.concatenate([np.ones((1, h.shape[1])), etf_["jahresende"][:, :, 0]])
    nb = np.concatenate([c[:, V + 4:V + 12], c[:, V + 15:]], 1)
    g = dict(calmar=c[:, 0] > halten, dd=etf_["dd"][:, 0] <= 0.20, jahre=(stand[1:] > stand[:-1]).mean(0) >= 0.6, nachbarn=(c[:, 0] > 0) & (nb.min(1) >= 0.7 * c[:, 0]),
             kosten2=c[:, V] > halten, trades=etf_["verkaeufe"][:, 0] >= 30)
    e = {"Calmar über A": (zwei[:, :, 0] > 1).all(0), "auch bei doppelten Kosten": np.stack([y["calmar"][:, V] > y["calmar"][:, V + 1] for y in x]).all(0),
         "auch bei gleichem Rücksetzer": np.stack([y["calmar"][:, V + 2] > y["calmar"][:, V + 3] for y in x]).all(0), "alle Gates": np.stack(list(g.values())).all(0)}
    if V > 2:
        e["Umgebung"] = ((zwei[:, :, 1:] > 1).all(0).sum(1) >= 10)
    return {**e, **{f"Gate {k}": v for k, v in g.items()}}, {**{m: y[:, :-1] for m, y in w.items()}, "zwei": zwei[:, :, 0].T}


def wette(lk: np.ndarray, zins0: np.ndarray, h: np.ndarray, start: int) -> np.ndarray:
    """Täglicher Ertrag der Regel als Wette auf beide Richtungen: bei Anteil 1 ganz auf den Euro, bei 0 ganz auf den Dollar. Ertrag = Kursänderung plus Zinsunterschied
    (ohne Aufschlag und Kosten), wie in den Aufsätzen. Der Anteil eines Tages wirkt wie im Rechner erst ab dem nächsten Kurs. Die erste Zeile gehört zum Kurstag start + 1."""
    return (h[start - 1:-2] / (ZWOELFTEL / 2) - 1) * (np.diff(lk, axis=0) + np.diff(zins0)[:, None])[start:]


def im_dollar(lk: np.ndarray, zins0: np.ndarray, h: np.ndarray, start: int, wann=slice(None)) -> np.ndarray:
    """Sharpe-Zahl dieser Wette je Welt: mittlerer Ertrag geteilt durch Schwankung, aufs Jahr gerechnet. wann: nur diese Zeilen."""
    x = wette(lk, zins0, h, start)[wann]
    return x.mean(0) / x.std(0) * JAHR ** 0.5


def trend_staerke(R: dict, o: OhneTrend, ziel: float, laenge: int, start: int, n: int = 200) -> float:
    """Wie schnell muss der Euro in den Phasen steigen und fallen (je Kurstag), damit die Regel des Kandidaten im Mittel die Sharpe-Zahl `ziel` erreicht?"""
    lk, zins0 = o.welten(range(900000, 900000 + n)), np.log(np.cumprod(waehrung.zins_faktor(o.tage, R, 0.0)))
    weg = np.cumsum(erfundene_phasen(len(o.tage), laenge, range(900000, 900000 + n)), axis=0)

    def mittel(d):
        x = np.add(lk, d * weg)
        return float(im_dollar(x, zins0, alle_anteile(x, o.zins, [KANDIDAT])[:, :, 0], start).mean())
    a, b = 0.0, 0.002
    for _ in range(14):
        m = (a + b) / 2
        a, b = (m, b) if mittel(m) < ziel else (a, m)
    return b


def erfundene_phasen(tage: int, laenge: int, nummern) -> np.ndarray:
    return np.stack([phasen(tage, laenge, np.random.default_rng([SAAT, int(i), 99])) for i in nummern], 1)


def besteht(null: dict, m: str, w: np.ndarray, falsch: np.ndarray) -> dict[str, np.ndarray]:
    """Die Proben für erfundene Welten, je Welt ja oder nein. w: Maß (Welt, Variante), falsch: dasselbe für den verschobenen Kandidaten (Welt, Verschiebung)."""
    e = {"Probe 1": (1 + (falsch >= w[:, [0]] - 1e-12).sum(1)) / (1 + falsch.shape[1]) <= GRENZE_1}
    e["Probe 2"] = np.logical_and.reduce([anteil(null[a][m][:, 0], w[:, 0]) <= g for a, g in GRENZE_2.items()])
    if w.shape[1] > 1:
        e["Probe 2, beste der 20"] = np.logical_and.reduce([anteil(null[a][m].max(1), w.max(1)) <= g for a, g in GRENZE_2.items()])
    return e


def _schief_je_welt(h: np.ndarray, lk: np.ndarray, bb, um: np.ndarray) -> dict[str, np.ndarray]:
    """Probe 1 in vielen Welten zugleich: h (Kurstag, Welt) ist das Muster des Kandidaten in jeder Welt. Ergebnis je (Welt, Verschiebung)."""
    x = []
    for b in bb:
        wo = VOR + (b.wissen[:, None] - VOR - um[None]) % (len(h) - VOR)
        g = np.swapaxes(h[wo], 1, 2)                                            # (Handelstag, Welt, Verschiebung)
        x.append(rechne(b, np.concatenate([g, np.zeros((*g.shape[:2], 1), np.uint8)], 2), lk))
    return {m: y[:, :-1] for m, y in werte(*x, a=len(um)).items()}


def _zaehlen(e: dict, proben: dict) -> dict:
    """Anteil der Welten, die eine Bedingung erfüllen. alles: alle Bedingungen zugleich, je Maß."""
    grund = np.logical_and.reduce([v for k, v in e.items() if not k.startswith("Gate ")])
    return dict(bedingungen={k: float(v.mean()) for k, v in e.items()},
                proben={m: {**{k: float(v.mean()) for k, v in q.items()}, "beide Proben": float(np.logical_and.reduce(list(q.values())).mean()),
                            "alles": float(np.logical_and.reduce([grund, *q.values()]).mean())} for m, q in proben.items()})


def eiche_trends(R: dict, null: dict, n: int = ERFUNDENE, paket: int = 20, sag=print) -> dict:
    """Erfundene Dollarkurse mit eingebauten Trends: Wie oft besteht der Kandidat?"""
    o, bb, out = OhneTrend(R, "zufall"), buehnen(R), {}
    start, dazu = int(bb[1].wissen[0]), [q for q in nachbarn(KANDIDAT) if q["absicherung"] != KANDIDAT["absicherung"]]
    um = verschieben(len(o.tage), np.random.default_rng([SAAT, 7]), KLEINE_PROBE)
    zins0 = np.log(np.cumprod(waehrung.zins_faktor(o.tage, R, 0.0)))
    for nr, (name, (ziel, laenge)) in enumerate(STAERKEN.items()):
        d = trend_staerke(R, o, ziel, laenge, start) if ziel else 0.0
        teile, maße, schief, guete = [], [], [], []
        for i in range(0, n, paket):
            nummern = range(1000000 + 10000 * nr + i, 1000000 + 10000 * nr + min(i + paket, n))
            lk = o.welten(nummern, d * erfundene_phasen(len(o.tage), laenge, nummern))
            h = alle_anteile(lk, o.zins, MIT_A)
            e, w = bedingungen(h, lk, bb, alle_anteile(lk, o.zins, dazu))
            teile.append(e)
            maße.append(w)
            schief.append(_schief_je_welt(h[:, :, 0], lk, bb, um))
            guete.append(im_dollar(lk, zins0, h[:, :, 0], start))
        e = {k: np.concatenate([x[k] for x in teile]) for k in teile[0]}
        w, f = ({m: np.concatenate([x[m] for x in y]) for m in y[0]} for y in (maße, schief))
        out[name] = dict(ziel=ziel, laenge=laenge, punkte_im_jahr=100 * JAHR * d, sharpe=float(np.concatenate(guete).mean()), sharpe_streuung=float(np.concatenate(guete).std()),
                         calmar=np.median(w["zwei"], 0).tolist(), vorsprung=float(np.median(w["gesamt"][:, 0])),
                         **_zaehlen(e, {m: besteht(null, m, w[m], f[m]) for m in MASSE}))
        sag(name, out[name])
    return out


def vorwissen(o: OhneTrend, treffer: float, n: int, rng) -> np.ndarray:
    """Anteile (Kurstag, n): Die Regel kennt für jedes Quartal mit dieser Trefferquote, ob der abgesicherte ETF den normalen schlägt. Jede Ziehung beginnt ihre Quartale
    an einem anderen Tag. Der Anteil eines Tages wirkt erst ab dem nächsten Kurs, darum zählt die Änderung ab dort."""
    stand, N, out = np.add(o.lk, o.zins), len(o.tage), np.zeros((len(o.tage), n), np.uint8)
    for j in range(n):
        ab = np.append(np.arange(int(rng.integers(0, QUARTAL)), N - 2, QUARTAL), N - 2)
        steigt = stand[ab[1:] + 1] > stand[ab[:-1] + 1]
        sagt = np.where(rng.random(len(steigt)) < treffer, steigt, ~steigt)
        for a, b, s in zip(ab[:-1], ab[1:], sagt):
            out[a:b, j] = ZWOELFTEL * s
    return out


def eiche_vorwissen(R: dict, null: dict, n: int = 400, sag=print) -> dict:
    """Echter Dollarkurs, aber eine Regel mit Wissen über die Zukunft. Fällt sie trotzdem durch, taugt die Probe nicht."""
    o, bb, out = OhneTrend(R, "zufall"), buehnen(R), {}
    um, lk = verschieben(len(o.tage), np.random.default_rng([SAAT, 8]), KLEINE_PROBE), np.repeat(o.lk[:, None], n, 1)
    ruhe = [np.logical_and(b.tage >= daten.tag(CORONA[0]), b.tage <= daten.tag(CORONA[1])) for b in bb]
    for nr, q in enumerate(TREFFER):
        h = vorwissen(o, q, n, np.random.default_rng([SAAT, 9, nr]))
        e, w = bedingungen(np.stack([h, np.zeros_like(h)], 2), lk, bb)
        f = [_schief_je_welt(h[:, i:i + 20], lk[:, i:i + 20], bb, um) for i in range(0, n, 20)]
        f = {m: np.concatenate([x[m] for x in f]) for m in MASSE}
        g = np.stack([h[bb[0].wissen], np.zeros((len(bb[0].tage), n), np.uint8)], 2)
        g[ruhe[0], :, 0] = 0                                                     # in diesen drei Monaten wie A
        x = rechne(bb[0], g, lk)["calmar"]
        out[f"{round(100 * q)} %"] = dict(calmar=np.median(w["zwei"], 0).tolist(), vorsprung=float(np.median(w["gesamt"][:, 0])),
                                          ohne_corona=float(np.median(zu_a(x[:, [0]], x[:, [1]]))), **_zaehlen(e, {m: besteht(null, m, w[m], f[m]) for m in MASSE}))
        sag(q, out[f"{round(100 * q)} %"])
    return out


# ---------------------------------------------------------------------------
# 7 Die echten Varianten
ALLE = VARIANTEN + list(FEST.values()) + [A]                                     # A steht in der letzten Spalte
GATES = SimpleNamespace(kosten=rechner.KOSTEN, halten_alle=False, mischung=True, min_trades=30, nachbarn=nachbarn)
ANDERE = {"Pfund, FTSE": ("ftse", "eur_je_gbp"), "Yen, Nikkei": ("nikkei", "eur_je_jpy"), "Franken, SMI": ("smi", "eur_je_chf"), "Dollar, Nasdaq": ("nasdaq", "eur_je_usd")}


def name(taktik: dict) -> str:
    """Lesbarer Name einer Variante."""
    p = taktik.get("absicherung", {"art": "fest", "anteil": 0.0})
    if p["art"] == "fest":
        return {0.0: "A unverändert", 0.5: "immer zur Hälfte abgesichert", 1.0: "immer abgesichert"}[p["anteil"]]
    n = [str(x) for x in p["laengen"]]
    liste = n[0] if len(n) == 1 else f"{', '.join(n[:-1])} und {n[-1]}"
    wie = f"über dem Durchschnitt von {liste} Tagen" if p["art"] == "durchschnitt" else f"höher als vor {liste} Monaten"
    return f"{'Drittel: ' if len(n) > 1 else ''}{wie}, {'Kassakurs' if p['kurs'] == 'kassa' else 'Kurs mit Zins'}"


def tafel(b: Buehne, x: dict, v: int) -> dict:
    """Die Kennzahlen einer Spalte aus `rechne` (erste Welt)."""
    return dict(monat=100 * (float(x["stand"][0, v]) ** (1 / (12 * b.jahre)) - 1), dd=-100 * float(x["dd"][0, v]), calmar=float(x["calmar"][0, v]), orders_jahr=float(x["orders"][0, v]) / b.jahre)


def ohne_zukunft(R: dict) -> None:
    fehler = zukunft.pruefe(VARIANTEN, lambda r: [etf(r), nachbau(r)], R)
    if fehler:
        raise AssertionError(f"Blick in die Zukunft: {fehler}")


def lernen(R: dict) -> dict:
    """Alle 20 bis 2012, nur diese Zeit. Ausgewählt wird nichts, der Kandidat stand vorher fest."""
    ohne_zukunft(R)
    o, b, a = OhneTrend(R), buehne(nachbau(R), None, LERNEN_BIS, "Nasdaq in Euro 1972–2012"), len(ALLE) - 1
    lk = o.lk[:, None]
    h = alle_anteile(lk, o.zins, ALLE)[b.wissen]
    x = rechne(b, h, lk)
    v = {n: vorsprung(x, teile, a)[0] for n, teile in (("1972–2012", (0, 1)), ("1972–1994", (0,)), ("1995–2012", (1,)))}
    return dict(varianten=[dict(name=name(t), abgesichert=float(h[:, 0, i].mean() / ZWOELFTEL), **tafel(b, x, i), vorsprung={n: float(y[i]) for n, y in v.items()}) for i, t in enumerate(ALLE)])


def halten_werte(bb, lk: np.ndarray) -> dict[str, np.ndarray]:
    """Dreimal Halten (normal, abgesichert, halb und halb), gemessen mit den Maßen der Proben. Das bekäme eine Regel ohne Können."""
    x = [rechne(b, np.repeat(np.array([0, 12, 6, 0], np.uint8)[None, None], len(b.tage), 0), lk, np.concatenate([_halten_spalten(b.tage), b.soll[:, None]], 1), np.array([0, 0, 0, 0.1])) for b in bb]
    return {m: y[0, :3] for m, y in werte(*x, a=3).items()}


def gates(taktik: dict, korb: Korb) -> dict:
    """Die sechs Gates 2013–2020. „Halten“ ist das beste von dreien: normal, abgesichert, halb und halb."""
    g = pruefung.gates(GATES, taktik, korb, *pruefung.PRUEFEN)
    g["massstab"]["abgesichert"] = pruefung.ohne_verlauf(pruefung.konto(pruefung.fest(korb, [korb.rolle("abgesichert")]), korb, *pruefung.PRUEFEN, 0.0))
    ziel = max(x["calmar"] for x in g["massstab"].values())
    g["gates"].update(calmar=bool(g["ergebnis"]["calmar"] > ziel), kosten2=bool(g["doppelte_kosten"]["calmar"] > ziel))
    return {**g, "bestanden": all(g["gates"].values()), "ziel": float(ziel), "nachbarn_ueber_halten": int(sum(x["calmar"] > ziel for x in g["nachbarn"]))}


def startmonate(korb: Korb, lk: np.ndarray, h: np.ndarray) -> dict:
    """85 Startmonate (Januar 2011 bis Januar 2018), Ende immer Dezember 2020: Wie oft schlägt der Kandidat Halten (das beste von dreien), wie oft A? h: seine Anteile."""
    c = []
    for m in np.arange(np.datetime64("2011-01", "M"), np.datetime64("2018-02", "M")):
        b = buehne(korb, f"{m}-01")
        wer = np.stack([h[b.wissen], *(np.full(len(b.tage), x, np.uint8) for x in (0, 0, 12, 6))], 1)[:, None]
        c.append(rechne(b, wer, lk, np.concatenate([np.repeat(b.soll[:, None], 2, 1), _halten_spalten(b.tage)], 1), np.array([0.1, 0.1, 0, 0, 0]))["calmar"][0])
    c = np.array(c)
    return dict(zahl=len(c), gate=int((c[:, 0] > c[:, 2:].max(1)).sum()), ueber_a=int((c[:, 0] > c[:, 1]).sum()), a_ueber_normal=int((c[:, 1] > c[:, 2]).sum()), a_ueber_allen=int((c[:, 1] > c[:, 2:].max(1)).sum()))


def gleich_tief(b: Buehne, h: np.ndarray, lk: np.ndarray, ziel: float) -> np.ndarray:
    """Ø Monat je Variante, wenn ihr Einsatz so weit verkleinert wird, dass der größte Rücksetzer `ziel` (in %, negativ) nicht übersteigt. Nie mehr als 100 %.
    Dieselbe Halbierung wie in runde10.py, nur für alle zugleich. h: Anteile (Handelstag, 1, Variante)."""
    V = h.shape[2]
    unten, oben, x, gut = np.zeros(V), np.ones(V), np.ones(V), np.zeros(V)
    for _ in range(15):
        y = rechne(b, h, lk, b.soll[:, None] * x, 0.1 * x)
        ok = -100 * y["dd"][0] >= ziel - 0.005
        gut = np.where(ok, 100 * (y["stand"][0] ** (1 / (12 * b.jahre)) - 1), gut)
        unten, oben = np.where(ok, x, unten), np.where(ok, oben, x)
        x = np.where(unten == 1, 1.0, (unten + oben) / 2)
    return gut


def ort(b: Buehne, wer: dict) -> dict:
    """Die Zahlen für den Bericht, gerechnet mit dem gewohnten Rechner: Kennzahlen, doppelte Kosten, Handel zum Schluss und einen Tag später, Käufe und Verkäufe im Jahr."""
    k, von, d = b.korb, daten.datum(b.tage[0]), {}
    for n, t in wer.items():
        W = gewichte(t, k)
        zeit = handelszeit(W, k, von, ENDE, 0.1)
        d[n] = dict(_kurz(zeit["eroeffnung"]), doppelt=_kurz(pruefung.konto(W, k, von, ENDE, 0.1, 2 * rechner.KOSTEN)), schluss=_kurz(zeit["schluss"]),
                    tag_spaeter=_kurz(zeit["tag_spaeter"]), orders_jahr=auftraege(W, k, von, ENDE, 0.1)["je_jahr"])
    for n, ks in (("Halten", [0]), ("Halten abgesichert", [1]), ("Halten halb und halb", [0, 1])):
        d[n] = _kurz(pruefung.konto(pruefung.fest(k, ks), k, von, ENDE, 0.0))
    return d


def dollar_anteil(b: Buehne, lk: np.ndarray, von: str, bis: str) -> dict:
    """Welcher Teil von Gewinn und Schwankung von A kommt vom Dollar? Der Ertrag jedes Tages wird zerlegt: Dollar = was die Position durch den Wechselkurs gewann oder
    verlor, Rest = Nasdaq und Kosten. Schwankung je Woche, weil Wechselkurs und Börsenschluss nicht zur selben Uhrzeit entstehen."""
    dollar, c2, N, bar, vorher, teile = np.exp(np.subtract(lk[b.gestern], lk[b.heute])), rechner.KOSTEN / 200, 0.0, 1.0, 1.0, []
    for t in range(len(b.tage)):
        d = N * b.usd[t] * (dollar[t] - 1)
        N *= b.usd[t] * dollar[t]
        alles = bar + N
        z = b.soll[t] * alles - N
        if z < 0 and (-z > 0.1 * alles or b.soll[t] == 0):
            bar, N = bar - z * (1 - c2), N + z
        elif z > 0.1 * alles:
            z = min(z, max(bar, 0.0) / (1 + c2))
            bar, N = bar - z * (1 + c2), N + z
        N *= b.idt[t]
        teile.append((d / vorher, (bar + N) / vorher - 1))
        vorher = bar + N
    s = rechner.zeitraum(b.tage, von, bis)
    d, r = np.array(teile)[s].T
    woche = np.unique(np.add(b.tage[s], 3) // 7, return_inverse=True)[1]
    dw, rw = np.bincount(woche, d), np.bincount(woche, r)
    return dict(gewinn=float(d.sum() / r.sum()), schwankung=float(np.cov(dw, rw)[0, 1] / rw.var(ddof=1)), punkte_im_monat=100 * float(d.sum()) / (12 * (b.tage[s][-1] - b.tage[s][0]) / 365.25),
                ohne_dollar_schwankt=float((rw - dw).std() / rw.std()), stand=float(vorher))


def fremder_markt(R: dict, index: str, kurs: str) -> Korb:
    """Ein anderer Index in DM und Euro, einmal mit und einmal ohne seine Währung. Die Zinsen fehlen hier: Der abgesicherte läuft wie der Index in der eigenen Währung."""
    r, fx = R[index], R[kurs]
    i = int(np.searchsorted(fx.tage, max(int(r.tage[0]) - 400, daten.tag(KURS_AB))))
    w = mehrmarkt(index, "Korb in Euro", [("nasdaq", "aktie", r, fx, r), ("abgesichert", "aktie", r, None, r)], daten.datum(max(int(r.tage[0]), int(fx.tage[i]))))
    return _mit_kurs(w, {"kassa": (fx.tage[i:], np.divide(1.0, fx.close[i:]))})


def andere_waehrungen(R: dict, n: int = VERSCHIEBUNGEN) -> dict:
    """Hilft dieselbe feste Regel auch anderswo? Gemessen an „immer derselbe mittlere Anteil abgesichert“, dazu dasselbe Muster zur falschen Zeit."""
    out = {}
    for nr, (titel, (index, kurs)) in enumerate(ANDERE.items()):
        b = buehne(fremder_markt(R, index, kurs), name=titel)
        lk = np.log(b.korb.welt.kurse["kassa"][1])[:, None]
        h = alle_anteile(lk, np.zeros(len(lk)), [KANDIDAT])[:, 0, 0].astype(float)
        mittel, um = np.full((len(b.tage), 1, 1), h[b.wissen].mean()), verschieben(len(h), np.random.default_rng([SAAT, 5, nr]), n)
        x = rechne(b, np.concatenate([h[b.wissen][:, None, None], mittel], 2), lk)
        wo = VOR + (b.wissen[:, None] - VOR - um[None]) % (len(h) - VOR)
        y = vorsprung(rechne(b, np.concatenate([h[wo][:, None], mittel], 2), lk), (0, 1, 2), n)[0, :-1]
        v = {k: float(vorsprung(x, teile, 1)[0, 0]) if x["tage"][list(teile)].sum() > JAHR else None for k, teile in (("ganz", (0, 1, 2)), ("bis 1994", (0,)), ("ab 1995", (1, 2)))}
        out[titel] = dict(ab=str(daten.datum(b.tage[0]).date()), abgesichert=float(mittel[0, 0, 0] / ZWOELFTEL), regel=tafel(b, x, 0), immer_gleich=tafel(b, x, 1), vorsprung=v, p=float(anteil(y, v["ganz"])))
    return out


def echter_etf(R: dict) -> dict:
    """Dieselbe Rechnung mit den echten Kursen von NQSE.DE, seit es ihn gibt. Tage ohne Umsatz fallen in beiden Rechnungen weg, damit die Tage gleich sind."""
    d = waehrung.lies("NQSE.DE")
    echt, m = daten._reihe("NQSE.DE", daten._sauber("NQSE.DE", d[d["volume"] > 0]), None, je_tag=True), waehrung.abgesichert(R["SXRV.DE"], R, R["eur_je_usd"])
    i, j = (np.flatnonzero(np.isin(x, y)) for x, y in ((echt.tage, m.tage), (m.tage, echt.tage)))
    zwei = {"echt": Reihe(echt.name, echt.tage[i], echt.handel[i], echt.close[i], np.ones(len(i))),
            "modell": Reihe(m.name, m.tage[j], (m.tr * m.handel / m.close)[j], m.tr[j], np.ones(len(j)))}
    out = dict(ab=str(daten.datum(echt.tage[i][0]).date()), tage=len(i))
    for n, z in zwei.items():
        k = etf(R, z)
        out[n] = {x: _kurz(pruefung.konto(gewichte(t, k), k, daten.datum(k.welt.tage[0]), ENDE, 0.1)) for x, t in (("Kandidat", KANDIDAT), ("immer abgesichert", FEST["immer abgesichert"]), ("A", A))}
    return out


def trends_im_dollar(R: dict, o: OhneTrend, start: int, n: int = ERFUNDENE, paket: int = 100) -> dict:
    """Hatte der echte Dollarkurs lange Trends? Die Regel allein auf dem Dollar, ohne Nasdaq, je Zeitabschnitt: Sharpe-Zahl echt, in Welten ohne lange Trends, und wie viele von
    diesen Welten mindestens so gut sind."""
    zins0, t = np.log(np.cumprod(waehrung.zins_faktor(o.tage, R, 0.0))), o.tage[start + 1:]
    wann = {k: np.logical_and(t >= daten.tag(von), t <= daten.tag(bis)) for k, (von, bis) in
            {"1972–2020": ("1972-01-01", ENDE), "1972–1994": ("1972-01-01", "1994-12-31"), "1995–2020": ("1995-01-01", ENDE), "2013–2020": pruefung.PRUEFEN}.items()}

    def guete(lk):
        h = alle_anteile(lk, o.zins, [KANDIDAT])[:, :, 0]
        return np.stack([im_dollar(lk, zins0, h, start, w) for w in wann.values()])
    echt, null = guete(o.lk[:, None])[:, 0], np.concatenate([guete(o.welten(range(i, min(i + paket, n)))) for i in range(0, n, paket)], 1)
    return {k: dict(echt=float(echt[i]), ohne_trends=float(null[i].mean()), p=float(anteil(null[i], echt[i]))) for i, k in enumerate(wann)}


def zusatzfragen(R: dict, o: OhneTrend, bb, h: np.ndarray, n: int) -> dict:
    """Alles, was nur zum Bericht gehört und nichts entscheidet. h: Anteile (Kurstag, Variante aus ALLE)."""
    a, lk, na, x, fx = len(ALLE) - 1, o.lk[:, None], R["nasdaq"], R["SXRV.DE"], R["eur_je_usd"]
    ab75, d = buehne(nachbau(R), "1975-01-01", ENDE, "Nasdaq in Euro 1975–2020"), {}
    y = rechne(ab75, h[ab75.wissen][:, None, [0, a]], lk)
    d["ab_1975"] = dict(kandidat=tafel(ab75, y, 0), a=tafel(ab75, y, 1), vorsprung=float(vorsprung(y, (0, 1, 2), 1)[0, 0]))
    g = h[bb[0].wissen][:, None, [0, a]].copy()                                  # von Februar bis April 2020 dasselbe wie A
    g[np.logical_and(bb[0].tage >= daten.tag(CORONA[0]), bb[0].tage <= daten.tag(CORONA[1]))] = 0
    y = rechne(bb[0], g, lk)
    d["ohne_corona"] = dict(kandidat=tafel(bb[0], y, 0), a=tafel(bb[0], y, 1))
    gleich = [buehne(etf(R, x), pruefung.PRUEFEN[0]), buehne(nachbau(R, na, fx))]  # zweimal derselbe normale ETF: Was kosten Schwelle und Umschichten allein?
    d["zwei_gleiche"] = [{n: _kurz(pruefung.konto(gewichte(t, b.korb), b.korb, daten.datum(b.tage[0]), ENDE, 0.1))
                          for n, t in (("A in einem ETF", A), ("A je zur Hälfte in zwei gleichen", FEST["immer zur Hälfte"]), ("Kandidat mit zwei gleichen", KANDIDAT))} for b in gleich]
    d["aufschlag"] = {str(s): [_kurz(pruefung.konto(gewichte(KANDIDAT, k), k, daten.datum(b.tage[0]), ENDE, 0.1))
                               for b, k in zip(bb, (etf(R, waehrung.abgesichert(x, R, fx, s)), nachbau(R, waehrung.abgesichert(na, R, None, s))))] for s in (0.2, 0.8)}
    d["startmonate"], d["echter_etf"], d["andere"] = startmonate(bb[0].korb, lk, h[:, 0]), echter_etf(R), andere_waehrungen(R, n)
    d["trends"] = trends_im_dollar(R, o, int(bb[1].wissen[0]), min(n, ERFUNDENE))
    d["dollar"] = {"1985–2012": dollar_anteil(bb[1], o.lk, "1985-01-01", LERNEN_BIS), "2013–2020": dollar_anteil(bb[0], o.lk, *pruefung.PRUEFEN)}
    return d


def pruefen(R: dict, null: dict, eichung: dict, n: int = VERSCHIEBUNGEN, sag=print) -> dict:
    """Einmal: alle 20 in beiden Zeiträumen, Gates und Proben. Es entscheidet nur der vorher festgelegte Kandidat, die anderen 19 zeigen die Umgebung."""
    ohne_zukunft(R)
    m, V, a, o, bb = eichung["mass"], len(VARIANTEN), len(ALLE) - 1, OhneTrend(R), buehnen(R)
    lk = o.lk[:, None]
    h = alle_anteile(lk, o.zins, ALLE)
    x, x2 = ([rechne(b, h[b.wissen], lk, kosten=f * rechner.KOSTEN) for b in bb] for f in (1, 2))
    w, halten = {k: y[0] for k, y in werte(*x, a=a).items()}, halten_werte(bb, lk)
    um, schief = verschieben(len(o.tage), np.random.default_rng([SAAT, 6]), n), []
    for i in range(0, n, 100):
        schief.append(falsche_zeit(h[:, 0, :V], lk, bb, um[i:i + 100]))
        sag(f"Probe 1: {min(i + 100, n)} von {n}")
    schief = {k: np.concatenate([y[k] for y in schief]) for k in MASSE}

    def p(mass, wert, v=0):
        """So oft war das Muster des Kandidaten (v = 0) zur falschen Zeit oder in Welten ohne Trends mindestens so gut. v = None: das beste der 20."""
        return [float(anteil(y[mass].max(1) if v is None else y[mass][:, v], wert)) for y in (schief, *(null[q] for q in GRENZE_2))]
    proben = {k: {"Kandidat": p(k, w[k][0]), "beste der 20": p(k, w[k][:V].max(), None), "A": p(k, w[k][a]), "Halten": p(k, halten[k][0]),
                  **{t: p(k, w[k][V + i]) for i, t in enumerate(FEST)}} for k in MASSE}
    orte = {b.name: ort(b, {"Kandidat": KANDIDAT, **FEST, "A": A}) for b in bb}
    ziel, zeilen = [pruefung.konto(gewichte(A, b.korb), b.korb, daten.datum(b.tage[0]), ENDE, 0.1, einsatz=0.5) for b in bb], []
    tiefe = [gleich_tief(b, h[b.wissen], lk, k["dd"]) for b, k in zip(bb, ziel)]
    for v, t in enumerate(ALLE[:-1]):
        tief = [float(y[v]) for y in tiefe]
        z = dict(name=name(t), zahlen=[tafel(b, y, v) for b, y in zip(bb, x)], doppelt=[float(y["calmar"][0, v]) for y in x2], gleich_tief=tief,
                 abgesichert=[float(h[b.wissen, 0, v].mean() / ZWOELFTEL) for b in bb], werte={k: float(w[k][v]) for k in MASSE},
                 vorsprung={k: float(vorsprung(y, teile, a)[0, v]) for k, y, teile in (("1972–1994", x[1], (0,)), ("1995–2020", x[1], (1, 2)), ("1972–2012", x[1], (0, 1)), ("2013–2020, ETF", x[0], (2,)))})
        if v < V:
            g, q = gates(t, bb[0].korb), p(m, w[m][v], v)
            z.update(gates=g["gates"], probe1=q[0], probe2=dict(zip(GRENZE_2, q[1:])))
            z["erfuellt"] = {"1 höherer Calmar als A": all(y["calmar"][0, v] > y["calmar"][0, a] for y in x), "1 auch bei doppelten Kosten": all(y["calmar"][0, v] > y["calmar"][0, a] for y in x2),
                             "1 mehr Rendite bei gleichem Rücksetzer": all(k > i["monat"] for k, i in zip(tief, ziel)), "2 alle Gates": g["bestanden"], "3 Probe 1": q[0] <= GRENZE_1,
                             "4 Probe 2": all(i <= j for i, j in zip(q[1:], GRENZE_2.values())), "4 Probe 2, beste der 20": all(i <= j for i, j in zip(proben[m]["beste der 20"][1:], GRENZE_2.values()))}
            z["erfuellt"] = {k: bool(y) for k, y in z["erfuellt"].items()}
        zeilen.append(z)
        sag(z["name"])
    umgebung = sum(all(y["calmar"][0, v] > y["calmar"][0, a] for y in x) for v in range(1, V))
    bed = {**zeilen[0]["erfuellt"], "5 Umgebung": bool(umgebung >= 10)}
    return dict(mass=m, orte=orte, gates=gates(KANDIDAT, bb[0].korb), a=dict(zahlen=[tafel(b, y, a) for b, y in zip(bb, x)], doppelt=[float(y["calmar"][0, a]) for y in x2], gleich_tief=[k["monat"] for k in ziel]),
                varianten=zeilen, proben=proben, umgebung=int(umgebung), bedingungen=bed, besser_als_a=all(bed.values()), offene_spur=[z["name"] for z in zeilen[1:V] if all(z["erfuellt"].values())],
                **zusatzfragen(R, o, bb, h[:, 0], n))


def nutzen(R: dict, eichung: dict, n: int = ERFUNDENE, paket: int = 20) -> dict:
    """Nachtrag, entscheidet nichts: Wie viel brächte die Regel in den erfundenen Dollarkursen der Eichung, und wie viel brächte es dort, stur immer die Hälfte abzusichern?
    Je Stärke der mittlere Vorsprung vor A über alle Tage und wie oft die Regel vor der sturen Hälfte liegt. Dazu dasselbe mit dem echten Kurs."""
    o, bb = OhneTrend(R, "zufall"), buehnen(R)

    def messen(lk):
        h = alle_anteile(lk, o.zins, [KANDIDAT, FEST["immer zur Hälfte"], A])
        return ueber_alles(*(rechne(b, h[b.wissen], lk) for b in bb), 2)[:, :2]
    out = {}
    for name, x in eichung["trends"].items():
        d, ab = x["punkte_im_jahr"] / (100 * JAHR), 1000000 + 10000 * list(STAERKEN).index(name)                          # dieselben Welten wie in eiche_trends
        v = np.concatenate([messen(o.welten(q, d * erfundene_phasen(len(o.tage), x["laenge"], q))) for q in (range(ab + i, ab + min(i + paket, n)) for i in range(0, n, paket))])
        out[name] = dict(kandidat=float(np.median(v[:, 0])), haelfte=float(np.median(v[:, 1])), besser=float((v[:, 0] > v[:, 1]).mean()))
    k, h = messen(o.lk[:, None])[0]
    return {**out, "echter Dollarkurs": dict(kandidat=float(k), haelfte=float(h), besser=None)}


def einzeln(kurz: dict, lang: dict, a: int) -> dict[str, np.ndarray]:
    """Der Vorsprung vor A in jedem Zeitraum für sich, ohne die Regel „der schlechtere zählt“."""
    return {"1972–2012": vorsprung(lang, (0, 1), a), "2013–2020": vorsprung(kurz, (2,), a), "1972–2020": ueber_alles(kurz, lang, a)}


def je_zeitraum(R: dict, n: int = WELTEN, n1: int = VERSCHIEBUNGEN) -> dict:
    """Nachtrag, entscheidet nichts: beide Proben für jeden Zeitraum für sich. Die angemeldeten Proben zählen den schlechteren, und das ist 2013–2020. Ist der Vorsprung
    wenigstens in der langen Zeit mehr als Zufall? Verschiebungen und Welten sind dieselben wie in `pruefen`. Je Zeitraum: [falsche Zeit, 4 Wochen, 12 Wochen]."""
    o, bb, V = OhneTrend(R), buehnen(R), len(VARIANTEN)
    lk = o.lk[:, None]
    h, um = alle_anteile(lk, o.zins, MIT_A), verschieben(len(o.tage), np.random.default_rng([SAAT, 6]), n1)
    echt = {k: x[0, :V] for k, x in einzeln(*(rechne(b, h[b.wissen], lk) for b in bb), V).items()}
    schief = [falsche_zeit(h[:, 0, :V], lk, bb, um[i:i + 100], einzeln) for i in range(0, n1, 100)]
    null = [{k: np.concatenate([x[k] for x in schief]) for k in echt}, *(ohne_trend(R, art, n, sag=lambda *x: None, messen=einzeln) for art in GRENZE_2)]
    return {k: dict(vorsprung=float(e[0]), kandidat=[float(anteil(x[k][:, 0], e[0])) for x in null], beste=[float(anteil(x[k].max(1), e.max())) for x in null]) for k, e in echt.items()}


# ---------------------------------------------------------------------------
# 8 Schritte
def angemeldet() -> bool:
    with PROTOKOLL.open(encoding="utf-8", newline="") as f:
        return any(z["familie"] == IM_PROTOKOLL for z in csv.DictReader(f, delimiter=";"))


def _null(art: str) -> dict[str, np.ndarray]:
    """Die Welten ohne lange Trends, einmal gerechnet und gespeichert."""
    p = protokoll.ordner(FAMILIE) / f"ohne_trend_{art}.npz"
    if not p.exists():
        np.savez_compressed(p, **ohne_trend(waehrung.alle_reihen(), art, sag=lambda *x: print(*x, flush=True)))
    with np.load(p) as d:
        return {k: d[k] for k in d.files}


def schritt_eichen() -> dict:
    if not angemeldet():
        raise SystemExit("Erst anmelden (suchprotokoll.csv), dann rechnen.")
    R, null = waehrung.alle_reihen(), {a: _null(a) for a in GRENZE_2}

    def sag(*x):
        print(*x, flush=True)
    wissen = eiche_vorwissen(R, null, sag=sag)
    trends = eiche_trends(R, null, sag=sag)
    passt = {m: {k: wissen["75 %"]["proben"][m][k] >= 0.8 for k in ("Probe 1", "Probe 2")} for m in MASSE}
    b = {m: trends[LITERATUR]["proben"][m]["beide Proben"] for m in MASSE if all(passt[m].values())}
    mass = max(b, key=b.get) if b else None                                      # nur Maße, mit denen eine Regel mit viel Vorwissen auch besteht
    mass = "calmar" if "calmar" in b and b["calmar"] >= b[mass] - 0.05 else mass
    null_a, start = {m: float(m == "calmar") for m in MASSE}, int(buehne(nachbau(R)).wissen[0])                            # null_a: so viel bekäme A selbst
    sockel, zins0 = {}, np.log(np.cumprod(waehrung.zins_faktor(OhneTrend(R).tage, R, 0.0)))
    for art in GRENZE_2:
        o = OhneTrend(R, art)
        lk = o.welten(range(ERFUNDENE // 2))
        sockel[art] = float(im_dollar(lk, zins0, alle_anteile(lk, o.zins, [KANDIDAT])[:, :, 0], start).mean())
    return dict(mass=mass, passt=passt, sockel=sockel, vorwissen=wissen, trends=trends,
                ohne_koennen={a: {m: dict(kandidat_vor_a=float((x[m][:, 0] > null_a[m]).mean()), eine_der_20_vor_a=float((x[m].max(1) > null_a[m]).mean()),
                                          umgebung=float((np.sort(x[m][:, 1:], 1)[:, -10] > null_a[m]).mean())) for m in MASSE} for a, x in null.items()})


def schritt_lernen() -> dict:
    e = protokoll.lade(FAMILIE, "eichen")
    if not (e and e["mass"]):
        raise SystemExit("Erst `eichen`: Ohne passende Probe wird keine echte Variante gerechnet.")
    d = lernen(waehrung.alle_reihen())
    protokoll.aufschreiben(FAMILIE, "lernen", VARIANTEN, lernen=[z["calmar"] for z in d["varianten"][:len(VARIANTEN)]])
    return d


def schritt_pruefen() -> dict:
    if not protokoll.lade(FAMILIE, "lernen"):
        raise SystemExit("Erst `lernen`, dann 2013–2020.")
    return pruefen(waehrung.alle_reihen(), {a: _null(a) for a in GRENZE_2}, protokoll.lade(FAMILIE, "eichen"), sag=lambda *x: print(*x, flush=True))


def schritt_nachtrag() -> dict:
    if not protokoll.lade(FAMILIE, "pruefen"):
        raise SystemExit("Erst `pruefen`, das hier ist nur ein Nachtrag.")
    R = waehrung.alle_reihen()
    return dict(nutzen=nutzen(R, protokoll.lade(FAMILIE, "eichen")), je_zeitraum=je_zeitraum(R))


SCHRITTE = {"eichen": schritt_eichen, "lernen": schritt_lernen, "pruefen": schritt_pruefen, "nachtrag": schritt_nachtrag}


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    was = sys.argv[1] if len(sys.argv) > 1 else ""
    if was == "text":
        from sim.suche import runde11_text
        print(runde11_text.text())
    elif was in SCHRITTE:
        print(f"gespeichert: {protokoll.speichere(FAMILIE, was, SCHRITTE[was]())}")
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
