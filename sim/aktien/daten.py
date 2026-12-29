"""Daten fuer die Einzelaktien-Suche: S&P-500-Mitglieder zum Stichtag und Tageskurse.

Mitglieder: fja05680/sp500 (GitHub), Tickers so, wie sie am Tag gehandelt wurden, ab 1996.
Kurse: Yahoo ueber yfinance (auto_adjust: dividenden- und splitbereinigt). Yahoo fuehrt nur heutige
Symbole. Deshalb werden Umbenennungen bis zum letzten Ticker verfolgt; Titel ohne Kurs (pleite,
uebernommen, Ticker neu vergeben) fehlen und werden je Jahr gezaehlt.

Cache: data/aktien/ (nicht im Repo). Kein Broker, kein Schluessel.
"""
from __future__ import annotations

import hashlib
import pickle
import time
from pathlib import Path

import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=FutureWarning)

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "aktien"
QUELLE = "https://raw.githubusercontent.com/fja05680/sp500/master/"
DATEIEN = {"intervalle.csv": "S%26P%20500%20Ticker%20Intervals.csv",
           "aenderungen.csv": "inputs/sp500_changes.csv"}
EXTRA = ["^GSPC", "EURUSD=X"]
START = "1995-06-01"
# Uebernommen oder pleite: danach handelt die Aktie nicht mehr. Liefert Yahoo unter dem Ticker noch
# lange danach Kurse, gehoert das Symbol inzwischen einer anderen Firma.
ENDE_OHNE_HANDEL = {"acquired", "bankruptcy"}
NEU_VERGEBEN_TAGE = 90
# Yahoo fuehrt unter dem Symbol Kurse einer anderen Firma als der in der Liste (Nachpruefung PR #31, 2026-12-29).
# Wert: Bis zu diesem Tag (ausschliesslich) gehoeren die Kurse der anderen Firma; None = immer.
FREMD = {
    "SW": "2024-07-08",    # vorher Smurfit Kappa, die Liste meint MeadWestvaco/WestRock
    "IR": "2020-03-03",    # 2017-05-12 bis 2020: Gardner Denver, die Liste meint das alte Ingersoll-Rand
    "ELV": "2004-12-01",   # 2001 bis 2004: Anthem, die Liste meint WellPoint Health Networks
    "GAP": None,           # heute The Gap, die Liste meint Great Atlantic & Pacific Tea
    "GIC": None,           # heute Global Industrial, die Liste meint General Instrument
    "EP": None,            # heute Empire Petroleum, die Liste meint El Paso
    "CPWR": None,          # heute Ocean Thermal, die Liste meint Compuware
}
# Suchfilter dazu: Beginnt die Mitgliedszeit mehr als 90 Tage vor dem ersten Kurs und gibt es Kurse in der
# Mitgliedszeit, gehoert der Kurs meist einer spaeteren Firma. Diese Mitgliedszeit faellt dann ganz weg.
# Ausnahmen, nachgesehen: die Kurse gehoeren dem Titel, der den Platz im Index hatte.
FREMD_TAGE = 90
ECHT = {"MAR",             # Marriott International, neu ab 1998-03, Platz im Index ging ueber
        "FOX", "FOXA",     # Fox Corporation ab 2019-03, Nachfolger von 21st Century Fox im Index
        "NWSA",            # News Corp, neu ab 2013-06, Nachfolger im Index
        "UA"}              # Under Armour, ab 2016 Klasse C unter UA, dieselbe Firma


def _holen(name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if not p.exists():
        import httpx
        r = httpx.get(QUELLE + DATEIEN[name], headers={"User-Agent": "aktien-suche/1.0"}, timeout=60,
                      follow_redirects=True)
        r.raise_for_status()
        p.write_bytes(r.content)
    return p


def yahoo(sym: str) -> str:
    return sym.replace(".", "-")


def intervalle(iv: pd.DataFrame | None = None, ch: pd.DataFrame | None = None) -> pd.DataFrame:
    """Mitgliedszeiten mit Yahoo-Symbol. Spalten: ticker, company, start, ende (NaT = noch Mitglied),
    grund (Grund des Ausscheidens), kette (Id der Firma ueber Umbenennungen), symbol (Yahoo)."""
    if iv is None:
        iv = pd.read_csv(_holen("intervalle.csv"))
    if ch is None:
        ch = pd.read_csv(_holen("aenderungen.csv"))
    iv = iv.copy()
    iv["start"] = pd.to_datetime(iv["start_date"])
    iv["ende"] = pd.to_datetime(iv["end_date"])
    rm = ch[ch["action"] == "remove"].copy()
    rm["date"] = pd.to_datetime(rm["date"])
    grund = {(r.ticker, r.date): (r.reason, r.related) for r in rm.itertuples()}
    iv["grund"] = [grund.get((t, e), (None, None))[0] if pd.notna(e) else None
                   for t, e in zip(iv["ticker"], iv["ende"])]
    # Nachfolger nur bei Umbenennung: Intervall des neuen Tickers, das am selben Tag beginnt. Bei "domicile"
    # (Sitz ins Ausland) nennt "related" die Firma, die den Platz im Index bekam, nicht einen Nachfolger.
    # Als Kette gezaehlt, waeren diese Titel Jahre zu frueh waehlbar (Nachpruefung PR #24, 2026-12-28).
    beginn = {(t, s): i for i, (t, s) in enumerate(zip(iv["ticker"], iv["start"]))}
    nach = {}
    for i, (t, e) in enumerate(zip(iv["ticker"], iv["ende"])):
        if pd.isna(e):
            continue
        g, rel = grund.get((t, e), (None, None))
        if g == "rename" and isinstance(rel, str):
            j = beginn.get((rel, e))
            if j is not None and j != i:
                nach[i] = j
    vor = {j: i for i, j in nach.items()}
    kette, symbol = [0] * len(iv), [""] * len(iv)
    for i in range(len(iv)):
        a = i
        while a in vor:
            a = vor[a]
        z, seen = a, {a}
        while z in nach and nach[z] not in seen:
            z = nach[z]; seen.add(z)
        kette[i] = a
        symbol[i] = yahoo(iv["ticker"].iloc[z])
    iv["kette"], iv["symbol"] = kette, symbol
    # Ticker neu vergeben: Yahoo-Historie gehoert der Kette mit dem juengsten Beginn
    iv["neu_vergeben"] = False
    for s, g in iv.groupby("symbol"):
        if g["kette"].nunique() > 1:
            besitzer = g.loc[g["start"].idxmax(), "kette"]
            iv.loc[g.index[g["kette"] != besitzer], "neu_vergeben"] = True
    return iv[["ticker", "company", "start", "ende", "grund", "kette", "symbol", "neu_vergeben"]]


def kurse_laden(symbole: list[str], start: str = START, pause: float = 1.5, stueck: int = 40) -> dict:
    """Tageskerzen (Open, Close) je Symbol, Cache data/aktien/kurse.pkl. Fehlende Symbole stehen als None."""
    import yfinance as yf
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / "kurse.pkl"
    alt = pickle.loads(p.read_bytes()) if p.exists() else {}
    offen = [s for s in dict.fromkeys(symbole) if s not in alt]
    for k in range(0, len(offen), stueck):
        teil = offen[k:k + stueck]
        try:
            df = yf.download(teil, start=start, auto_adjust=True, progress=False, group_by="ticker",
                             threads=True)
        except Exception as e:  # Netz: Teil spaeter erneut
            print("  Abruf fehlgeschlagen:", str(e)[:120]); time.sleep(10); continue
        for s in teil:
            try:
                d = df[s][["Open", "Close"]].dropna(how="all") if isinstance(df.columns, pd.MultiIndex) \
                    else df[["Open", "Close"]].dropna(how="all")
            except KeyError:
                d = None
            alt[s] = d if d is not None and len(d) > 20 else None
        p.write_bytes(pickle.dumps(alt))
        print(f"  Kurse {min(k + stueck, len(offen))}/{len(offen)}", flush=True)
        time.sleep(pause)
    return alt


class Markt:
    """Matrizen Tage x Titel: open, close (vorgetragen fuer die Bewertung), gueltig (echter Schluss am
    Tag), mitglied (Stichtag-Mitglied mit Kurs). Dazu Index (^GSPC) und EURUSD."""

    def __init__(self, tage, titel, open_, close, gueltig, mitglied, index, eurusd, info=None):
        self.tage, self.titel = pd.DatetimeIndex(tage), list(titel)
        self.open, self.close, self.gueltig, self.mitglied = open_, close, gueltig, mitglied
        self.index, self.eurusd, self.info = index, eurusd, info or {}

    @staticmethod
    def bauen(iv: pd.DataFrame, kurse: dict) -> "Markt":
        spx = kurse["^GSPC"]
        tage = spx.index[spx.index >= pd.Timestamp(START)]
        syms = sorted({s for s in iv["symbol"] if kurse.get(s) is not None})
        T, K = len(tage), len(syms)
        col = {s: j for j, s in enumerate(syms)}
        O = np.full((T, K), np.nan); C = np.full((T, K), np.nan)
        for s in syms:
            d = kurse[s].reindex(tage)
            O[:, col[s]] = d["Open"].to_numpy(); C[:, col[s]] = d["Close"].to_numpy()
        C[C <= 0] = np.nan; O[O <= 0] = np.nan
        gueltig = ~np.isnan(C)
        M = np.zeros((T, K), bool)
        roh = np.zeros(T, int)            # Mitglieder laut Liste (mit und ohne Kurs)
        fremd = np.zeros(T, int)          # Mitglieder, deren Kurs bei Yahoo einer anderen Firma gehoert
        ti = tage.to_numpy()
        for r in iv.itertuples():
            a = np.searchsorted(ti, np.datetime64(r.start))
            b = T if pd.isna(r.ende) else np.searchsorted(ti, np.datetime64(r.ende))
            roh[a:b] += 1
            if r.neu_vergeben or r.symbol not in col:
                continue
            j = col[r.symbol]
            erst = kurse[r.symbol].index.min()
            if r.symbol in FREMD:
                bis = FREMD[r.symbol]
                if bis is None:
                    fremd[a:b] += 1
                    continue
                c = max(a, int(np.searchsorted(ti, np.datetime64(pd.Timestamp(bis)))))
                fremd[a:min(c, b)] += 1
                a = c
                if a >= b:
                    continue
            elif r.symbol not in ECHT and erst > max(r.start, tage[0]) + pd.Timedelta(days=FREMD_TAGE) \
                    and (pd.isna(r.ende) or erst < r.ende):
                fremd[a:b] += 1
                continue
            if r.grund in ENDE_OHNE_HANDEL and pd.notna(r.ende):
                letzte = kurse[r.symbol].index.max()
                if letzte > r.ende + pd.Timedelta(days=NEU_VERGEBEN_TAGE):
                    continue
            M[a:b, j] = True
        M &= gueltig
        Cf = pd.DataFrame(C).ffill().to_numpy()
        Of = np.where(np.isnan(O), Cf, O)              # fehlt die Eroeffnung: letzter Schluss
        fx = kurse["EURUSD=X"]["Close"].reindex(tage).ffill().to_numpy()
        info = {"mitglieder_liste": roh, "mitglieder_kurs": M.sum(1), "fremd": fremd}
        return Markt(tage, syms, Of, Cf, gueltig, M, spx["Close"].reindex(tage).to_numpy(), fx, info)

    def abdeckung(self) -> pd.DataFrame:
        d = pd.DataFrame({"liste": self.info["mitglieder_liste"], "mit_kurs": self.info["mitglieder_kurs"]},
                         index=self.tage)
        j = d.groupby(d.index.year).mean()
        j["anteil"] = j["mit_kurs"] / j["liste"]
        return j


def fassung() -> str:
    """Kennung fuer Code und Liste. Aendert sich eine davon, wird markt.pkl neu gebaut (Nachpruefung PR #31:
    sonst rechnete die Suche still mit dem alten Zwischenspeicher)."""
    h = hashlib.sha256(Path(__file__).read_bytes())
    for name in DATEIEN:
        p = CACHE / name
        h.update(p.read_bytes() if p.exists() else b"-")
    return h.hexdigest()[:16]


def markt(neu: bool = False) -> Markt:
    p = CACHE / "markt.pkl"
    if p.exists() and not neu:
        m = pickle.loads(p.read_bytes())
        if getattr(m, "fassung", None) == fassung():
            return m
        print("  markt.pkl passt nicht zu Code oder Liste, baue neu", flush=True)
    iv = intervalle()
    kurse = kurse_laden(EXTRA + sorted(set(iv["symbol"])))
    m = Markt.bauen(iv, kurse)
    m.fassung = fassung()
    p.write_bytes(pickle.dumps(m))
    return m
