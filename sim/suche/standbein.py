"""Zweites Standbein neben Kandidat A (Suche 6): Rechner, Zeiträume und der Vergleich „gleicher größter Rücksetzer“.

Kandidat A bleibt genau, wie er ist (Regeltext: gemeinsam/wissen/taktik-suche-1.md). Ein Teil des übrigen Geldes geht in eine zweite Anlage:
  fester Anteil   z. B. A mit halbem Einsatz und immer 25 % Trendfonds
  auffüllen       A mit vollem Einsatz, die zweite Anlage bekommt einen Teil des Geldes, das gerade nicht im Nasdaq steckt

Ablauf an jedem Handelstag (das Soll von A kennt nur Schlusskurse davor):
  1. Alle Positionen laufen bis zum Handelskurs. Der Trendfonds hat keine Eröffnung, er wird zum Schluss des Handelstags gerechnet.
  2. A handelt wie immer: ab 10 Punkten Abstand (mal Einsatz), bei Soll 0 wird alles verkauft.
  3. Die zweite Anlage wird nur angeglichen, wenn sie mehr als 5 Punkte danebenliegt.
  4. Erst Verkäufe, dann Käufe. A hat Vorrang: Fehlt Geld, wird zweite Anlage verkauft. Nie über 100 %, kein Kredit.
Jede Anlage hat ihre eigenen Kosten. Bargeld bringt 0 %.

Wichtigste Zahl: Ø Monat bei gleichem größten Rücksetzer. Dafür wird das ganze Depot mit `lam` kleiner oder größer gestellt (Gewichte und Schwellen
mal lam, Rest bar), bis der größte Rücksetzer so groß ist wie bei A mit halbem Einsatz. Reicht das Geld nicht, bleibt es bei 100 %.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from sim.suche import daten, pruefung, rechner, trendfonds
from sim.suche.bausteine import gewichte
from sim.suche.vergleich import A
from sim.suche.welten import Korb, anleger_de, handelswelt

KOSTEN_A, KOSTEN_FONDS, KOSTEN_ETF = 0.1, 0.3, 0.1          # % je Rundreise: Nasdaq-ETF, Trendfonds (kleiner ETF), Geldmarkt/Gold/Anleihen
SCHWELLE_A, SCHWELLE_ZWEI = 0.10, 0.05                     # 10 Punkte (mal Einsatz) wie im Regeltext von A, 5 Punkte für die zweite Anlage
LERNEN, PRUEFEN = ("1985-01-01", "2012-12-31"), pruefung.PRUEFEN
WAEHRUNG = ("dollar", "euro")                              # Spalte 0: Dollar ungesichert (wie DBMFE), Spalte 1: Fonds auf Euro-Basis (wie EEAU)


@dataclass(frozen=True)
class Aufteilung:
    """einsatz: Einsatz von A. fest: fester Anteil der zweiten Anlage. quote: Anteil am freien Geld (auffüllen)."""
    name: str
    einsatz: float
    fest: float = 0.0
    quote: float = 0.0

    @property
    def lam_max(self) -> float:
        """Größte Vergrößerung ohne Kredit."""
        return 1.0 if self.quote else 1.0 / (self.einsatz + self.fest)


NUR_A = Aufteilung("A halb", 0.5)
AUFTEILUNGEN = [Aufteilung("A 50 % + 25 %", 0.50, fest=0.25), Aufteilung("A 50 % + 50 %", 0.50, fest=0.50), Aufteilung("A 70 % + 30 %", 0.70, fest=0.30),
                Aufteilung("A voll, halbes freies Geld", 1.0, quote=0.5), Aufteilung("A voll, ganzes freies Geld", 1.0, quote=1.0)]


# ---------------------------------------------------------------------------
# Zeiträume
@dataclass
class Strecke:
    """Ein Zeitraum mit allem, was A braucht, dazu Zinsen und Dollarkurs auf demselben Kalender."""
    name: str
    tage: np.ndarray
    on: np.ndarray               # Nasdaq-Anlage: letzter Schluss bis Handelskurs
    idt: np.ndarray              # Handelskurs bis Schluss
    soll: np.ndarray             # Soll von A bei vollem Einsatz
    ablesen: np.ndarray          # an welchen Tagen der Kontostand für den Rücksetzer zählt
    zins: np.ndarray             # (T,2) Tagesfaktor Geldmarkt: Dollar, Euro
    fx: np.ndarray               # Tagesfaktor des Dollars in Euro
    monat: np.ndarray            # laufende Nummer des Monats je Tag
    in_monaten: bool             # Lernen: der Fonds liegt nur als Monatswert vor
    andere: dict                 # Name -> (on, idt) der einfachen Alternativen
    korb: Korb
    von: str
    bis: str

    @property
    def T(self) -> int:
        return len(self.tage)

    @property
    def jahre(self) -> float:
        return (self.tage[-1] - self.tage[0]) / 365.25

    def teil(self, von, bis) -> "Strecke":
        """Ein kürzerer Abschnitt mit frischem Konto."""
        s = rechner.zeitraum(self.tage, von, bis)
        m = self.monat[s]
        return replace(self, tage=self.tage[s], on=self.on[s], idt=self.idt[s], soll=self.soll[s], ablesen=self.ablesen[s], zins=self.zins[s], fx=self.fx[s],
                       monat=m - m[0], andere={n: (a[s], b[s]) for n, (a, b) in self.andere.items()}, von=str(von), bis=str(bis))


def _tagesfaktor(kal: np.ndarray, vortag: int, tage: np.ndarray, wert: np.ndarray) -> np.ndarray:
    x = daten._asof(np.concatenate([[vortag], kal]), tage, wert)
    return x[1:] / x[:-1]


def monatsnummer(tage: np.ndarray) -> np.ndarray:
    m = tage.astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)
    return m - m[0]


def strecke(R: dict, name: str, korb: Korb, von, bis, in_monaten: bool, soll: np.ndarray | None = None) -> Strecke:
    w, s = korb.welt, rechner.zeitraum(korb.welt.tage, von, bis)
    k = korb.kern
    a = pruefung._erste_zeile(gewichte(A, korb)[:s.stop], s.start)[:, k] if soll is None else soll
    if not np.isfinite(a).all():
        raise ValueError("Soll von A hat Lücken")
    tage, vortag = w.tage[s], int(w.tage[s.start - 1])
    m = monatsnummer(tage)
    ende = np.concatenate([m[1:] != m[:-1], [True]])
    zins = np.stack([_tagesfaktor(tage, vortag, R[n].tage, R[n].tr) for n in ("geldmarkt_us", "geldmarkt_de")], 1)
    andere = {n: (w.on[s, i], w.idt[s, i]) for n, i in ((n, w.rollen.index(n)) for n in ("geldmarkt", "gold", "anleihen") if n in w.rollen)}
    return Strecke(name, tage, w.on[s, k], w.idt[s, k], a, ende if in_monaten else np.ones(len(tage), bool), zins,
                   _tagesfaktor(tage, vortag, R["eur_je_usd"].tage, R["eur_je_usd"].close), m, in_monaten, andere, korb, str(von), str(bis))


def strecken(R: dict) -> dict[str, Strecke]:
    """Lernen: Nachbau in Euro aus Indexdaten ab 1985 (so weit reicht der Trendfaktor). Prüfen: SXRV.DE und echte ETFs."""
    return {"lernen": strecke(R, "Lernen 1985–2012", Korb(anleger_de(R)), *LERNEN, True), "pruefen": strecke(R, "Prüfen 2013–2020", Korb(handelswelt(R)), *PRUEFEN, False)}


# ---------------------------------------------------------------------------
# Der Fonds auf dem Kalender einer Strecke
def fonds_mehr(st: Strecke, R: dict, art: str = "streng", symbole=None, extra: float = 0.0) -> np.ndarray:
    """Mehrertrag des echten Fonds bzw. Nachbaus über den US-Geldmarkt: je Monat (Lernen) oder je Handelstag (Prüfen)."""
    symbole = tuple(trendfonds.FONDS) if symbole is None else symbole
    if st.in_monaten:
        m, _ = trendfonds.mehrertrag(R, art, symbole, extra)
        erster = pd.Period(daten.datum(st.tage[0]), "M")
        x = m.reindex(pd.period_range(erster, periods=int(st.monat[-1]) + 1, freq="M")).to_numpy()
    else:
        r = trendfonds.korb(trendfonds.tafel(symbole))
        t = r.index.to_numpy().astype("datetime64[D]").astype(np.int64)
        x = _tagesfaktor(st.tage, int(st.korb.welt.tage[rechner.zeitraum(st.korb.welt.tage, st.von, st.bis).start - 1]), t, np.cumprod(1 + r.to_numpy())) - st.zins[:, 0]
    if not np.isfinite(x).all():
        raise ValueError(f"{st.name}: Fonds hat Lücken")
    return x


def fonds_wege(st: Strecke, mehr: np.ndarray) -> np.ndarray:
    """Tagesfaktoren des Fonds in Euro, (T, N, 2): Spalte 0 Dollar ungesichert, Spalte 1 Euro-Basis. mehr: (Einheiten,) oder (Einheiten, N).
    Im Lernzeitraum wird der Monatswert gleichmäßig auf die Handelstage verteilt, der Dollarkurs bleibt täglich echt."""
    x = mehr[:, None] if mehr.ndim == 1 else mehr
    if st.in_monaten:
        n = np.bincount(st.monat)
        ab = np.concatenate([[0], np.cumsum(n)[:-1]])
        zm = np.stack([np.multiply.reduceat(st.zins[:, c], ab) for c in range(2)], 1)
        g = (zm[:, None, :] + x[:, :, None]) ** (1.0 / n)[:, None, None]
        g = g[st.monat]
    else:
        g = st.zins[:, None, :] + x[:, :, None]
    g[:, :, 0] *= st.fx[:, None]
    return g


def wuerfeln(mehr: np.ndarray, stueck: int, n: int, rng) -> np.ndarray:
    """Fonds ohne Können: Mehrertrag auf Mittel null gebracht und in Stücken neu gewürfelt, (Einheiten, n)."""
    x, T = mehr - mehr.mean(), len(mehr)
    i = (rng.integers(0, T, (-(-T // stueck), 1, n)) + np.arange(stueck)[None, :, None]).reshape(-1, n)[:T] % T
    return x[i]


# ---------------------------------------------------------------------------
# Rechner
def rechne(st: Strecke, auf: list[Aufteilung], on2=None, idt2=None, spalte=None, lam=1.0, kosten=(KOSTEN_A, KOSTEN_FONDS), schwelle2=SCHWELLE_ZWEI, soll=None, stand_an=None) -> dict:
    """Viele Fonds mal viele Aufteilungen auf einmal.

    on2, idt2: (T, N, C) Tagesfaktoren der zweiten Anlage, spalte: (V,) welche der C Spalten eine Aufteilung nimmt, lam: Zahl oder (N, V).
    Gibt monat, dd (beide in %, je (N, V)), verkaeufe, umsatz_a und umsatz_zwei je Jahr zurück. stand_an: Nummern der Tage, an denen der Kontostand mit zurückkommt
    (Feld „stand“, (Tage, N, V)), „alle“ = jeder Tag."""
    V, T = len(auf), st.T
    on2 = np.ones((T, 1, 1)) if on2 is None else on2
    N, spalte = on2.shape[1], np.zeros(V, int) if spalte is None else np.asarray(spalte)
    lam = np.broadcast_to(np.asarray(lam, float), (N, V))
    e, f, q = (np.array([getattr(x, n) for x in auf]) for n in ("einsatz", "fest", "quote"))
    s2 = np.broadcast_to(np.asarray(schwelle2, float), (V,)) * lam
    a, c1, c2 = st.soll if soll is None else soll, kosten[0] / 200.0, kosten[1] / 200.0
    ea, s1, lf = e * lam, SCHWELLE_A * e * lam, f * lam
    H, Z, bar = np.zeros((N, V)), np.zeros((N, V)), np.ones((N, V))
    hoch, dd = np.ones((N, V)), np.zeros((N, V))
    verk, u1, u2 = np.zeros((N, V), int), np.zeros((N, V)), np.zeros((N, V))
    merken = np.zeros(T, bool)
    if stand_an is not None:
        merken[slice(None) if isinstance(stand_an, str) else stand_an] = True
    stand = []
    fuellt, zum_schluss = bool(q.any()), idt2 is None
    for t in range(T):
        H *= st.on[t]
        Z *= on2[t][:, spalte]
        G = bar + H + Z
        d1 = a[t] * ea * G - H
        d1 = np.where((np.abs(d1) > s1 * G) | ((a[t] == 0) & (H > 0)), d1, 0.0)
        ziel = lf * G
        if fuellt:
            frei = lam * G - (H + d1)
            ziel = ziel + q * np.where(frei > rechner.REST * G, frei, 0.0)              # ganz in A: Rundungsreste zählen nicht als freies Geld
        d2 = ziel - Z
        d2 = np.where((np.abs(d2) > s2 * G) | ((ziel == 0) & (Z > 0)), d2, 0.0)
        ab1, zu1, ab2, zu2 = np.minimum(d1, 0.0), np.maximum(d1, 0.0), np.minimum(d2, 0.0), np.maximum(d2, 0.0)
        bar = bar - ab1 * (1 - c1) - ab2 * (1 - c2)
        H += ab1
        Z += ab2
        mehr = np.minimum(np.maximum(zu1 * (1 + c1) - bar, 0.0) / (1 - c2), Z)               # A hat Vorrang: Fehlendes kommt aus der zweiten Anlage
        Z -= mehr
        bar += mehr * (1 - c2)
        zu1 = np.minimum(zu1, np.maximum(bar, 0.0) / (1 + c1))
        H += zu1
        bar -= zu1 * (1 + c1)
        zu2 = np.minimum(zu2, np.maximum(bar, 0.0) / (1 + c2))
        Z += zu2
        bar -= zu2 * (1 + c2)
        verk += (ab1 < -rechner.REST * G).astype(int) + (ab2 - mehr < -rechner.REST * G)
        u1 += (zu1 - ab1) / G
        u2 += (zu2 - ab2 + mehr) / G
        H *= st.idt[t]
        if not zum_schluss:
            Z *= idt2[t][:, spalte]
        if st.ablesen[t] or merken[t]:
            E = bar + H + Z
            if st.ablesen[t]:
                np.maximum(hoch, E, out=hoch)
                np.minimum(dd, E / hoch - 1, out=dd)
            if merken[t]:
                stand.append(E)
    E = bar + H + Z
    out = dict(monat=100 * (E ** (1 / (12 * st.jahre)) - 1), dd=100 * dd, verkaeufe=verk, umsatz_a=u1 / st.jahre / 2, umsatz_zwei=u2 / st.jahre / 2, lam=lam)
    if stand:
        out["stand"] = np.array(stand)
    return out


def massstab(st: Strecke, kosten=KOSTEN_A) -> dict:
    """A mit halbem Einsatz: Ø Monat und größter Rücksetzer, an denen alles gemessen wird."""
    x = rechne(st, [NUR_A], kosten=(kosten, 0.0))
    return dict(monat=float(x["monat"][0, 0]), dd=float(x["dd"][0, 0]))


def gleicher_ruecksetzer(st: Strecke, auf: list[Aufteilung], on2=None, idt2=None, spalte=None, ziel: float | None = None, runden: int = 14, genau: float = 0.02, **kw) -> dict:
    """Das ganze Depot so groß stellen, dass der größte Rücksetzer `ziel` (in %, negativ) erreicht, höchstens aber 100 % des Geldes.

    Der Rücksetzer wächst fast im Gleichschritt mit der Größe, macht aber kleine Sprünge, weil an der Handelsschwelle ein Auftrag kippt. Gesucht wird
    deshalb zwischen einer erlaubten und einer zu großen Stellung. Genommen wird die größte gerechnete Stellung, die `ziel` nicht unterschreitet."""
    ziel = massstab(st)["dd"] if ziel is None else ziel
    N, V = 1 if on2 is None else on2.shape[1], len(auf)
    oben = np.broadcast_to(np.array([x.lam_max for x in auf]), (N, V)).copy()
    lam, tief, hoch = 0.8 * oben, np.zeros((N, V)), oben * (1 + 1e-12)
    out = {k: np.zeros((N, V)) for k in ("monat", "dd", "verkaeufe", "umsatz_a", "umsatz_zwei", "lam")}
    offen = np.ones(N, bool)
    fertig = np.zeros((N, V), bool)
    for _ in range(runden):
        z = np.flatnonzero(offen)
        x = rechne(st, auf, None if on2 is None else on2[:, z], None if idt2 is None else idt2[:, z] if idt2.shape[1] == N else idt2, spalte, lam[z], **kw)
        voll = np.zeros((N, V))
        voll[z] = x["dd"]
        gut = np.zeros((N, V), bool)
        gut[z] = x["dd"] >= ziel - genau
        besser = gut & (lam > out["lam"]) & ~fertig
        for k in out:
            y = np.zeros((N, V))
            y[z] = x[k]
            out[k] = np.where(besser, y, out[k])
        tief, hoch = np.where(gut & ~fertig, np.maximum(tief, lam), tief), np.where(~gut & offen[:, None] & ~fertig, np.minimum(hoch, lam), hoch)
        fertig |= offen[:, None] & (((np.abs(voll - ziel) <= genau) & gut) | (gut & (lam >= oben)) | (hoch - tief < 0.002 * oben))
        offen = ~fertig.all(1)
        if not offen.any():
            break
        neu = lam * ziel / np.minimum(voll, -1e-6)
        neu = np.where((neu > tief) & (neu < hoch), neu, np.where(neu >= oben, oben, (tief + hoch) / 2))
        lam = np.where(fertig, lam, np.where((neu >= oben) & (hoch < oben), (tief + hoch) / 2, np.minimum(neu, oben)))
    out["fertig"] = fertig
    return out


def vorsprung(st: Strecke, auf, on2=None, idt2=None, spalte=None, mass: dict | None = None, **kw) -> np.ndarray:
    """Ø Monat bei gleichem Rücksetzer minus Ø Monat von A mit halbem Einsatz, in Prozentpunkten pro Monat, (N, V)."""
    mass = massstab(st) if mass is None else mass
    return gleicher_ruecksetzer(st, auf, on2, idt2, spalte, mass["dd"], **kw)["monat"] - mass["monat"]


# ---------------------------------------------------------------------------
def einfach(st: Strecke, auf: Aufteilung, on2=None, idt2=None, lam: float = 1.0, kosten=(KOSTEN_A, KOSTEN_FONDS), schwelle2=SCHWELLE_ZWEI) -> dict:
    """Langsame Schleife für EINE Aufteilung und EINEN Fonds, ohne Vektoren und mit eigener Buchführung. Nur zur Gegenprobe.
    Gibt den Kontoverlauf, jeden Auftrag (Tag, Anlage 1 oder 2, Betrag in Teilen des Kontos) und je Tag die Stellung zum Schluss (Nasdaq, zweite Anlage, bar) zurück."""
    halb1, halb2 = kosten[0] / 200, kosten[1] / 200
    nasdaq = zweite = 0.0
    bar, konto, auftraege, stellung = 1.0, [], [], []
    for t in range(st.T):
        nasdaq *= float(st.on[t])
        zweite *= 1.0 if on2 is None else float(on2[t])
        gesamt = bar + nasdaq + zweite
        soll = float(st.soll[t]) * auf.einsatz * lam
        kauf1 = kauf2 = 0.0
        abstand = soll - nasdaq / gesamt
        if abs(abstand) > SCHWELLE_A * auf.einsatz * lam or (soll == 0 and nasdaq > 0):
            if abstand < 0:
                verkauf = nasdaq - soll * gesamt
                nasdaq -= verkauf
                bar += verkauf * (1 - halb1)
                auftraege.append((t, 1, -verkauf / gesamt))
            else:
                kauf1 = abstand * gesamt
        frei = lam * gesamt - nasdaq - kauf1
        frei = frei if frei > rechner.REST * gesamt else 0.0
        wunsch = auf.fest * lam * gesamt + auf.quote * frei
        if abs(wunsch - zweite) > schwelle2 * lam * gesamt or (wunsch == 0 and zweite > 0):
            if wunsch < zweite:
                bar += (zweite - wunsch) * (1 - halb2)
                auftraege.append((t, 2, (wunsch - zweite) / gesamt))
                zweite = wunsch
            else:
                kauf2 = wunsch - zweite
        if kauf1 > 0:
            fehlt = kauf1 * (1 + halb1) - bar
            if fehlt > 0 and zweite > 0:
                raus = min(zweite, fehlt / (1 - halb2))
                zweite -= raus
                bar += raus * (1 - halb2)
                auftraege.append((t, 2, -raus / gesamt))
            kauf1 = min(kauf1, max(bar, 0.0) / (1 + halb1))
            nasdaq += kauf1
            bar -= kauf1 * (1 + halb1)
            auftraege.append((t, 1, kauf1 / gesamt))
        if kauf2 > 0:
            kauf2 = min(kauf2, max(bar, 0.0) / (1 + halb2))
            zweite += kauf2
            bar -= kauf2 * (1 + halb2)
            auftraege.append((t, 2, kauf2 / gesamt))
        nasdaq *= float(st.idt[t])
        zweite *= 1.0 if idt2 is None else float(idt2[t])
        konto.append(bar + nasdaq + zweite)
        stellung.append((nasdaq, zweite, bar))
    return dict(konto=np.array(konto), auftraege=auftraege, stellung=stellung)
