"""Marktbreite: Wie viele S&P-500-Mitglieder steigen mit?

  python -m sim.suche.breite            Kurse früherer Mitglieder holen (nur beim ersten Mal), Abdeckung je Jahr zeigen

Drei Kennzahlen je US-Handelstag, gerechnet nur mit Firmen, die an DIESEM Tag im Index waren und für die es Kurse gibt:
  breite200    Anteil über ihrem 200-Tage-Durchschnitt, in %
  breite50     Anteil über ihrem 50-Tage-Durchschnitt, Mittel der letzten 10 Tage, in %
  hochtief10   Anteil mit neuem 52-Wochen-Hoch minus Anteil mit neuem 52-Wochen-Tief, Mittel der letzten 10 Tage, in Punkten
Kurse mit wieder angelegten Ausschüttungen. So wird aus einer Abspaltung kein künstlicher Absturz (kerzen-nicht-verwenden.csv).

Mitglieder zum Stichtag: Änderungsliste und heutige Liste von Wikipedia, beides aus dem Kerzen-Archiv.
  - Umbenannte Firmen laufen unter ihrem heutigen Yahoo-Kürzel weiter (UMBENANNT, SONDER).
  - Kürzel, unter denen heute eine ANDERE Firma handelt, sind gesperrt (FREMD). Verglichen wurden dafür am 2026-12-29 Firmenname
    und erster Handelstag bei Yahoo mit dem Namen in der Liste, für alle 132 Titel, die nicht mehr im Index sind und Kurse haben.
  - Die Liste ist vor 2007 lückenhaft. Bei Firmen, deren Aufnahme nicht verzeichnet ist, gilt: von Anfang an dabei.
Kurse: heutige Mitglieder aus dem Kerzen-Archiv, frühere von Yahoo (quellen.titel_holen). Übernommene und pleitegegangene Firmen
hat Yahoo nicht mehr. Wie viele fehlen, zeigt `abdeckung`.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from sim.suche import quellen
from sim.suche.bausteine import gleitmittel
from sim.suche.daten import SIEGEL_AB, kalender, tag

NAMEN = ("breite200", "breite50", "hochtief10")
AB = "1999-01-04"                # Wertung beginnt hier: ab 1999 ist die Abdeckung groß genug (Regel und Zahlen: taktik-suche-3.md)
MATRIX_AB = "1997-06-01"         # so früh beginnen die Kurse, damit am ersten Wertungstag 252 Tage da sind
INDEX_GROESSE = 500
LUECKE = 5                       # so viele Handelstage ohne Kurs werden mit dem letzten Kurs überbrückt
MINDESTENS = 100                 # weniger zählbare Titel: keine Kennzahl

# altes Kürzel -> heutiges Yahoo-Kürzel derselben Firma
UMBENANNT = {
    "KFT": "MDLZ", "LUK": "JEF", "JEC": "J", "HRS": "LHX", "COG": "CTRA", "PCS": "TMUS", "PCLN": "BKNG", "SAI": "LDOS", "TYC": "JCI", "KORS": "CPRI",
    "FB": "META", "ADS": "BFH", "WLTW": "WTW", "UA-C": "UA", "FBHS": "FBIN", "ARNC": "HWM", "RE": "EG", "DWDP": "DD", "HFC": "DINO", "FLT": "CPAY",
    "FNM": "FNMA", "FRE": "FMCC", "NCR": "VYX", "JDSU": "VIAV", "FII": "FHI", "DLPH": "APTV", "CCE": "CCEP", "CSC": "DXC", "BHI": "BKR", "DV": "ATGE",
    "WYN": "TNL", "DPS": "KDP", "TSO": "ANDV", "JOYG": "JOY", "CCR": "CFC", "CDAY": "DAY"}
# (Kürzel, Tag, Aufnahme + oder Abgang -) -> Firma, wenn dasselbe Kürzel zu verschiedenen Zeiten zu verschiedenen Firmen gehörte
SONDER = {
    ("IR", "2010-11-17", "+"): "TT", ("UA", "2014-05-01", "+"): "UAA", ("Q", "2017-08-29", "+"): "IQV", ("Q", "2017-11-15", "-"): "IQV",
    ("BMS", "2019-06-07", "+"): "AMCR", ("BMS", "2019-06-11", "-"): "AMCR", ("ACE", "2016-01-19", "-"): "CB alt", ("T", "2005-11-18", "-"): "T alt",
    ("AN", "1998-12-11", "-"): "AN alt", ("SUN", "1998-12-11", "-"): "SUN alt", ("MCK", "1994-09-30", "-"): "MCK alt", ("AGN", "2015-03-23", "-"): "AGN alt",
    ("ACT", "1999-04-12", "+"): "AGN", ("GAS", "2011-12-12", "-"): "GAS alt", ("DD", "2017-09-01", "-"): "DD alt", ("DOW", "2017-09-01", "-"): "DD",
    ("FOX", "2015-09-18", "+"): "TFCF", ("ADT", "2012-10-01", "+"): "ADT alt", ("ADT", "2016-05-03", "-"): "ADT alt", ("CEG", "2012-03-13", "-"): "CEG alt",
    ("DELL", "2013-10-29", "-"): "DELL alt", ("SNDK", "2016-05-13", "-"): "SNDK alt", ("Q", "2011-03-31", "-"): "Q alt", ("CHK", "2018-03-19", "-"): "CHK alt",
    ("STR", "2010-06-30", "-"): "STR alt"}
# Yahoo-Kürzel, hinter denen heute eine andere Firma steht als in der Mitgliedszeit: nie verwenden
FREMD = {
    "ADCT": "ADC Therapeutics", "ADT": "ADT, neue Aktie ab 2018", "BEAM": "Beam Therapeutics", "BUD": "Anheuser-Busch InBev", "CPWR": "Ocean Thermal Energy",
    "DYN": "Dyne Therapeutics", "EP": "Empire Petroleum", "GENZ": "ein ETF", "GR": "unklarer Datensatz ohne Firmenname", "GRN": "ein CO2-Zertifikat",
    "KG": "Kestrel Group", "MI": "NFT Limited", "MMI": "Marcus & Millichap", "SE": "Sea Limited", "SII": "Sprott", "SUN": "Sunoco LP", "TE": "T1 Energy",
    "USL": "ein Öl-Fonds", "WB": "Weibo"}


# ---------------------------------------------------------------------------
# Mitglieder
def mitgliederliste(db=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(Änderungen, heutige Mitglieder) in der neuesten Fassung aus dem Kerzen-Archiv."""
    con = sqlite3.connect(f"file:{Path(db or quellen.kerzen_db()).as_posix()}?mode=ro", uri=True, timeout=60)
    try:
        a, k = (pd.DataFrame(json.loads(con.execute("SELECT inhalt FROM mitglieder WHERE art=? ORDER BY stand DESC LIMIT 1", (art,)).fetchone()[0]))
                for art in ("aenderungen", "aktuell"))
    finally:
        con.close()
    a.columns = ["datum", "plus", "plus_name", "minus", "minus_name", "grund", "belege"]
    a["datum"] = pd.to_datetime(a["datum"])
    k = pd.DataFrame(dict(symbol=k["Symbol"].str.replace(".", "-"), name=k["Security"], seit=pd.to_datetime(k["Date added"], errors="coerce")))
    return a, k


def _firma(kuerzel: str, datum, vorzeichen: str) -> str:
    s = kuerzel.replace("|", "").strip().replace(".", "-")
    return SONDER.get((s, str(pd.Timestamp(datum).date()), vorzeichen)) or UMBENANNT.get(s, s)


def mitgliedszeiten(aenderungen: pd.DataFrame, heute: pd.DataFrame) -> pd.DataFrame:
    """Eine Zeile je Mitgliedszeit: symbol, name, start (leer = Aufnahme nicht verzeichnet), ende (leer = heute noch dabei).
    Mitglied ist man ab `start` bis vor `ende`. Ein Titel kann mehrere Zeilen haben, auch überlappende (Umbenennung)."""
    offen, out = {}, []
    for r in aenderungen.sort_values("datum", kind="stable").itertuples():
        for kuerzel, name, vz in ((r.plus, r.plus_name, "+"), (r.minus, r.minus_name, "-")):
            if not isinstance(kuerzel, str) or not kuerzel.strip():
                continue
            s = _firma(kuerzel, r.datum, vz)
            if vz == "+":
                offen.setdefault(s, r.datum)
            else:
                out.append((s, name, offen.pop(s, pd.NaT), r.datum))
    # Wer nur eine Aufnahme hat und heute nicht dabei ist, ist irgendwann ohne Eintrag verschwunden (vier Titel vor 2000, alle ohne Kurse)
    out += [(r.symbol, r.name, r.seit, pd.NaT) for r in heute.itertuples(index=False)]
    return pd.DataFrame(out, columns=["symbol", "name", "start", "ende"])


def maske(zeiten: pd.DataFrame, tage: np.ndarray, symbole: list[str]) -> np.ndarray:
    """(T,N): War die Firma an diesem Tag im Index?"""
    M, nr = np.zeros((len(tage), len(symbole)), bool), {s: i for i, s in enumerate(symbole)}
    for r in zeiten.itertuples(index=False):
        if r.symbol in nr:
            a = 0 if pd.isna(r.start) else int(np.searchsorted(tage, tag(r.start)))
            z = len(tage) if pd.isna(r.ende) else int(np.searchsorted(tage, tag(r.ende)))
            M[a:z, nr[r.symbol]] = True
    return M


# ---------------------------------------------------------------------------
# Kurse
@dataclass
class Titel:
    """Tafel aller Titel auf dem US-Handelskalender."""
    tage: np.ndarray             # (T,)
    symbole: list
    bewegung: np.ndarray         # (T,N) Tagesbewegung samt Ausschüttung (Logarithmus), 0 ohne Kurs
    da: np.ndarray               # (T,N) Kurs an diesem Tag und am Tag davor vorhanden
    mitglied: np.ndarray         # (T,N)

    def bis(self, t: int) -> "Titel":
        n = int(np.searchsorted(self.tage, t, side="right"))
        return Titel(self.tage[:n], self.symbole, self.bewegung[:n], self.da[:n], self.mitglied[:n])


def tafel(tage: np.ndarray, kurse: dict[str, pd.DataFrame], zeiten: pd.DataFrame) -> Titel:
    """kurse: Symbol -> Tabelle mit close und dividende. Tage ohne Kurs werden bis zu LUECKE Tage lang überbrückt."""
    kal, symbole = kalender(tage), sorted(kurse)
    B, D = np.zeros((len(tage), len(symbole)), np.float32), np.zeros((len(tage), len(symbole)), bool)
    for j, s in enumerate(symbole):
        k = kurse[s]
        c = k["close"].where(k["close"] > 0).reindex(kal).ffill(limit=LUECKE).to_numpy(float)
        d = np.nan_to_num(k["dividende"].reindex(kal).to_numpy(float))
        with np.errstate(invalid="ignore"):
            r = np.log((c[1:] + d[1:]) / c[:-1])
        gut = np.isfinite(r)
        B[1:, j], D[1:, j] = np.where(gut, r, 0.0), gut
    return Titel(np.asarray(tage), symbole, B, D, maske(zeiten, tage, symbole))


def _kurse(zeiten: pd.DataFrame, tage: np.ndarray, db=None) -> dict[str, pd.DataFrame]:
    """Kurse aller Firmen, die im Zeitraum Mitglied waren. Zuerst das Kerzen-Archiv, dann die abgelegten früheren Titel."""
    from sim.kerzen import archiv
    db = db or quellen.kerzen_db()
    drin = zeiten[(zeiten["ende"].isna() | (zeiten["ende"] > kalender(tage[:1])[0])) & (zeiten["start"].isna() | (zeiten["start"] <= kalender(tage[-1:])[0]))]
    symbole = sorted({s for s in drin["symbol"] if s not in FREMD and " " not in s})
    ende = str((kalender(tage[-1:])[0] + pd.Timedelta(days=1)).date())
    out = {}
    for s, k in archiv.lesen(symbole, "1d", von=MATRIX_AB, bis=ende, db=db).items():
        d = archiv.dividenden(s, db)
        out[s] = pd.DataFrame(dict(close=k["close"], dividende=d[~d.index.duplicated()].reindex(k.index)))
    for s in symbole:
        if s not in out and (k := quellen.lies_titel(s)) is not None and len(k := k[(k.index >= MATRIX_AB) & (k.index < ende)]):
            out[s] = k
    return out


_CACHE: dict = {}


def lade(us_tage: np.ndarray) -> Titel:
    """Tafel auf den übergebenen US-Handelstagen (^GSPC). Kurse ab 2021 gibt es hier nicht: Sie wurden nie geholt."""
    if len(us_tage) and us_tage[-1] >= tag(SIEGEL_AB):
        from sim.suche import siegel
        raise siegel.SiegelFehler("Marktbreite ab 2021 ist versiegelt, die Kurse der früheren Mitglieder sind dafür nicht geholt.")
    if "titel" not in _CACHE:
        from sim.suche import daten
        voll = daten.reihen()["sp500"].tage                                 # einmal bis Ende 2020 bauen, danach nur noch abschneiden
        voll = voll[voll >= tag(MATRIX_AB)]
        zeiten = mitgliedszeiten(*mitgliederliste())
        _CACHE["titel"] = tafel(voll, _kurse(zeiten, voll), zeiten)
    return _CACHE["titel"].bis(int(us_tage[-1]) if len(us_tage) else 0)


# ---------------------------------------------------------------------------
# Kennzahlen (jeder Wert nutzt nur Tage bis zu seinem eigenen)
def _summe(x: np.ndarray, n: int) -> np.ndarray:
    """Summe der letzten n Zeilen, am Anfang über weniger."""
    s = np.cumsum(x, axis=0, dtype=np.float64 if x.dtype.kind == "f" else np.int32)
    out = s.copy()
    out[n:] -= s[:-n]
    return out


def _groesster(x: np.ndarray, n: int) -> np.ndarray:
    """Größter Wert der letzten n Zeilen: je Stück von n Zeilen das Maximum von vorn und von hinten, zusammengesetzt."""
    T, N = x.shape
    L = -(-T // n) * n
    y = np.full((L, N), -np.inf, x.dtype)
    y[:T] = x
    s = y.reshape(-1, n, N)
    vor = np.maximum.accumulate(s, axis=1).reshape(L, N)[:T]
    rueck = np.maximum.accumulate(s[:, ::-1], axis=1)[:, ::-1].reshape(L, N)[:T]
    out = vor.copy()
    out[n - 1:] = np.maximum(vor[n - 1:], rueck[:T - n + 1])
    return out


def kennzahlen(bewegung: np.ndarray, da: np.ndarray, mitglied: np.ndarray) -> dict[str, np.ndarray]:
    """Die drei Reihen aus NAMEN. Gezählt wird ein Titel nur, wenn er im ganzen Fenster ohne Lücke Kurse hat."""
    lp = np.cumsum(bewegung, axis=0, dtype=np.float64)
    p, out = np.exp(lp), {}

    def anteil(ja, zaehlt):
        n = zaehlt.sum(1)
        return np.where(n >= MINDESTENS, 100.0 * (ja & zaehlt).sum(1) / np.maximum(n, 1), np.nan)

    def voll(n):                                                            # n Kurse in Folge = n - 1 Bewegungen in Folge
        z = _summe(da, n - 1) == n - 1
        z[:n - 1] = False
        return z & mitglied

    out["breite200"] = anteil(p > _summe(p, 200) / 200, voll(200))
    out["breite50"] = gleitmittel(anteil(p > _summe(p, 50) / 50, voll(50)), 10)
    z = voll(252)
    lp = lp.astype(np.float32)
    minus = np.negative(lp)                                                 # nicht `-lp`: Mit altem numpy unter Python 3.14 überschriebe das lp (fallen.md)
    out["hochtief10"] = gleitmittel(anteil(lp >= _groesster(lp, 252), z) - anteil(minus >= _groesster(minus, 252), z), 10)
    return out


# ---------------------------------------------------------------------------
# Wie viele Mitglieder fehlen?
def abdeckung(t: Titel, zeiten: pd.DataFrame) -> pd.DataFrame:
    """Je Jahr (Mittel über die Handelstage): Firmen in der Liste, davon mit Kursen für den 200-Tage-Durchschnitt, Anteil von 500 und
    der geschätzte Fehler von breite200 in Punkten.

    Schätzung: Die fehlenden Firmen sind später ausgeschieden. Also vergleichen wir unter den vorhandenen die später ausgeschiedenen
    mit denen, die bis heute dabei sind. Fehler = fehlender Anteil x Unterschied der beiden Gruppen."""
    alle = maske(zeiten, t.tage, sorted(set(zeiten["symbol"]))).sum(1)
    bleibt = maske(zeiten[zeiten["ende"].isna()], t.tage, t.symbole)
    p = np.exp(np.cumsum(t.bewegung, axis=0, dtype=np.float64))
    z = _summe(t.da, 199) == 199
    z[:199] = False
    z &= t.mitglied
    ueber = (p > _summe(p, 200) / 200) & z
    with np.errstate(invalid="ignore", divide="ignore"):
        ging, und = np.invert(bleibt), np.logical_and                       # nicht `a & b` und `~a`, siehe kennzahlen: z und bleibt werden noch gebraucht
        d = 100 * (und(ueber, bleibt).sum(1) / und(z, bleibt).sum(1) - und(ueber, ging).sum(1) / und(z, ging).sum(1))
    c = z.sum(1) / INDEX_GROESSE
    x = pd.DataFrame({"liste": alle, "mit_kursen": z.sum(1), "anteil": 100 * c, "unterschied": d, "fehler": (1 - c) * np.abs(d)}, index=kalender(t.tage))
    return x[x["mit_kursen"] >= MINDESTENS].groupby(lambda i: i.year).mean()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from sim.suche import daten
    zeiten = mitgliedszeiten(*mitgliederliste())
    drin = zeiten[(zeiten["ende"].isna() | (zeiten["ende"] > MATRIX_AB)) & (zeiten["start"].isna() | (zeiten["start"] < SIEGEL_AB))]
    alle = set(drin["symbol"])
    symbole = sorted(s for s in alle if " " not in s and s not in FREMD)
    from sim.kerzen import archiv
    im_archiv = set(archiv.lesen(symbole, "1d", von="2000-01-01", bis=SIEGEL_AB, db=quellen.kerzen_db()))
    b = quellen.titel_holen([s for s in symbole if s not in im_archiv])
    print(f"{len(alle)} Firmen waren zwischen Mitte {MATRIX_AB[:4]} und 2020 Mitglied: {len(im_archiv)} mit Kursen im Archiv, {len(b['da'])} von Yahoo, "
          f"{len(b['fehlt'])} kennt Yahoo nicht mehr, bei {len(alle) - len(symbole)} gehört das Kürzel inzwischen einer anderen Firma (gesperrt)")
    t = lade(daten.reihen()["sp500"].tage)
    x = abdeckung(t, zeiten)
    print("\n| Jahr | in der Liste | mit Kursen | Anteil von 500 | geschätzter Fehler (Punkte) |\n|---|---|---|---|---|")
    for j, r in x.iterrows():
        print(f"| {j} | {r['liste']:.0f} | {r['mit_kursen']:.0f} | {r['anteil']:.0f} % | {r['fehler']:.1f} |")
    print(f"\nUnterschied bleibende minus ausgeschiedene Firmen, Mittel ab {AB[:4]}: {x['unterschied'][x.index >= int(AB[:4])].mean():.1f} Punkte")
    return 0


if __name__ == "__main__":
    sys.exit(main())
