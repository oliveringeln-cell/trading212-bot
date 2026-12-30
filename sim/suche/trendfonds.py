"""Daten für Suche 6: echte Trendfonds, der Trendfaktor von AQR und daraus ein Nachbau für die Zeit vor den Fonds.

  python -m sim.suche.trendfonds          fehlende Dateien holen, danach Güte und Abschlag zeigen (nur bis Ende 2020)

Quellen (frei, ohne Schlüssel)
  Yahoo        amerikanische Trendfonds, täglich, mit allen Kosten und Ausschüttungen (Spalte „Adj Close“)
  AQR          „Time Series Momentum: Factors, Monthly“ ab 1985: Mehrertrag über den Geldmarkt, monatlich, VOR allen Kosten
  Barclay CTA  Jahreswerte 1985–2020 des Index der echten Trendfonds (nach Gebühren), hier als feste Zahlen (BARCLAY)
Ablage: FORSCHUNG_DIR/trendfonds/ mit eigener bestand.json. Die anderen Dateien in FORSCHUNG_DIR bleiben unberührt.
Siegel: Alles wird schon beim Speichern am 31.12.2020 abgeschnitten. Was nicht auf der Platte liegt, kann niemand ansehen.

Fondskorb: an jedem Tag das einfache Mittel aller Fonds, die es an dem Tag und am Vortag gab. Nicht der beste, sondern der Durchschnitt.
Nachbau 1985–2009: US-Geldmarkt + k mal Faktor - fester Abschlag. k bringt den Faktor auf die Schwankung des Fondskorbs.
  „auftrag“  Abschlag = Abstand zwischen Faktor und Fondskorb in der gemeinsamen Zeit 2010–2020
  „streng“   Abschlag so groß, dass der Nachbau 1985–2009 im Jahr genauso viel bringt wie der Index der echten Trendfonds
  „index“    jedes Jahr bringt genau so viel wie der Index, nur der Verlauf innerhalb des Jahres kommt vom Faktor
Grund für „streng“: Mit dem Abschlag aus 2010–2020 brächte der Nachbau 1985–2009 rund 13 % im Jahr, die echten Trendfonds aber nur 9 %.
Ab 2010 gilt in jeder Fassung der echte Fondskorb.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd

from sim.suche import daten, quellen

BIS = "2020-12-31"
AQR = "https://www.aqr.com/-/media/AQR/Documents/Insights/Data-Sets/Time-Series-Momentum-Factors-Monthly.xlsx"
# Liste aus dem Auftrag. ASFYX und AMFAX sind zwei Anteilsklassen desselben Fonds (Gleichlauf 1,00) und zählen deshalb nur einmal.
FONDS = {"RYMFX": "Rydex/Guggenheim Managed Futures", "AQMIX": "AQR Managed Futures", "AMFAX": "AlphaSimplex Managed Futures", "MFTFX": "Arrow Managed Futures",
         "WTMF": "WisdomTree Managed Futures", "EVOIX": "Altegris Futures Evolution", "LCSIX": "LoCorr Long/Short Commodities", "EBSIX": "Campbell Systematic Macro",
         "PQTIX": "PIMCO TRENDS", "ABYIX": "Abbey Capital Futures", "DBMF": "iMGP DBi Managed Futures", "KMLM": "KraneShares Mount Lucas"}
DOPPELT = {"ASFYX": "AMFAX"}
# Standen nicht im Auftrag, gibt es aber bei Yahoo: nur zur Kontrolle, ob der Korb an seiner Auswahl hängt
WEITERE = {"AHLIX": "American Beacon AHL", "GMSSX": "Goldman Sachs Managed Futures", "FMF": "First Trust Managed Futures", "LFMIX": "LoCorr Macro Strategies"}
# Trendfonds, die es früher gab und zu denen Yahoo am 30.12.2026 nichts mehr liefert. Diese fehlen im Korb (Überlebende).
VERSCHWUNDEN = ("MFTIX", "GPFIX", "MHFIX", "CSAIX", "MFBTX", "DXMIX", "RTSIX", "PFFNX", "SKLIX")
FEHLERTAGE = {"RYMFX": ["2017-04-21"]}        # ein Tag -7,8 %, am nächsten +9,0 %, kein anderer Fonds: Ziffernfehler, ersetzt durch die Mitte
# Barclay CTA Index, Jahreswerte in %, nach Gebühren. Quelle: Tabelle von BarclayHedge, 2003–2014 gegengelesen in „A Comparison of CTA Indexes“ (Red Rock Capital 2015)
BARCLAY = {1985: 25.50, 1986: 3.82, 1987: 57.27, 1988: 21.76, 1989: 1.80, 1990: 21.02, 1991: 3.73, 1992: -0.91, 1993: 10.37, 1994: -0.65, 1995: 13.64, 1996: 9.12,
           1997: 10.89, 1998: 7.01, 1999: -1.19, 2000: 7.86, 2001: 0.84, 2002: 12.36, 2003: 8.69, 2004: 3.30, 2005: 1.71, 2006: 3.54, 2007: 7.64, 2008: 14.09,
           2009: -0.10, 2010: 7.05, 2011: -3.09, 2012: -1.70, 2013: -1.47, 2014: 7.21, 2015: -1.50, 2016: -1.23, 2017: 0.70, 2018: -3.17, 2019: 5.17, 2020: 5.43}
# Newedge/SG CTA Index (20 größte Trendfonds), Jahreswerte in %, aus derselben Arbeit von Red Rock Capital
SG_CTA = {2003: 15.75, 2004: 1.46, 2005: 3.20, 2006: 5.75, 2007: 8.05, 2008: 13.07, 2009: -4.30, 2010: 9.26, 2011: -4.45, 2012: -2.87, 2013: 0.75, 2014: 15.41}
AB_FONDS = "2010-01"                          # ab hier gilt der echte Fondskorb, davor der Nachbau
ARTEN = ("streng", "auftrag", "index")


# ---------------------------------------------------------------------------
# Holen und ablegen
def ordner():
    return quellen.ordner() / "trendfonds"


def _ablegen(name: str, df: pd.DataFrame, quelle: str) -> dict:
    df = df[df.index <= BIS]
    if df.empty:
        raise ValueError(f"{name}: keine Daten bis {BIS}")
    p, stempel = ordner() / f"{name}.csv.gz", datetime.now().strftime("%Y-%m-%d_%H%M%S")
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        alt = ordner() / "alt" / stempel
        alt.mkdir(parents=True, exist_ok=True)
        p.rename(alt / p.name)
    df.to_csv(p, index_label="datum", compression="gzip")
    return dict(quelle=quelle, geholt=stempel, zeilen=len(df), von=str(df.index[0].date()), bis=str(df.index[-1].date()))


def aqr_lesen(roh: bytes) -> pd.DataFrame:
    """Aus der Excel-Datei nur Monat und Gesamtfaktor nehmen (Spalte „TSMOM“, Mehrertrag als Bruchteil), am Siegel abgeschnitten."""
    import openpyxl
    blatt = openpyxl.load_workbook(io.BytesIO(roh), read_only=True, data_only=True).worksheets[0]
    z = [(x[0], float(x[1])) for x in blatt.iter_rows(max_col=2, values_only=True) if isinstance(x[0], datetime) and x[1] is not None]
    d = pd.DataFrame({"faktor": [b for _, b in z]}, index=pd.DatetimeIndex([a for a, _ in z]))
    return d[d.index <= BIS]


def holen(neu: bool = False) -> dict:
    """Fehlende Dateien holen. Yahoo wird mit Enddatum gefragt, die versiegelte Zeit kommt gar nicht erst an."""
    p = ordner() / "bestand.json"
    b = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    offen = [s for s in [*FONDS, *DOPPELT, *WEITERE] if neu or not (ordner() / f"{s}.csv.gz").exists()]
    if offen:
        import yfinance as yf
        raw = yf.download(offen, start="1990-01-01", end="2021-01-01", interval="1d", auto_adjust=False, actions=True, group_by="ticker", progress=False, threads=4)
        for s in offen:
            d = raw[s].rename(columns={"Close": "close", "Adj Close": "adj", "Dividends": "dividende"}).reindex(columns=["close", "adj", "dividende"]).dropna(subset=["close"])
            d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
            b[s] = _ablegen(s, d[~d.index.duplicated(keep="last")], "yahoo")
        time.sleep(2)
    if neu or not (ordner() / "AQR_TSMOM.csv.gz").exists():
        b["AQR_TSMOM"] = _ablegen("AQR_TSMOM", aqr_lesen(quellen._http(AQR)), "aqr.com, Time Series Momentum: Factors, Monthly")
    ordner().mkdir(parents=True, exist_ok=True)
    neu_p = p.with_suffix(".neu")
    neu_p.write_text(json.dumps(b, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(neu_p, p)
    return b


def lies(name: str) -> pd.DataFrame:
    p = ordner() / f"{name}.csv.gz"
    if not p.exists():
        raise FileNotFoundError(f"{p} fehlt. Erst holen: python -m sim.suche.trendfonds")
    d = pd.read_csv(p, index_col="datum", parse_dates=["datum"], compression="gzip")
    if d.index[-1] > pd.Timestamp(BIS):
        raise ValueError(f"{name}: Kurse nach {BIS} auf der Platte, das Siegel wäre gebrochen")
    return d


# ---------------------------------------------------------------------------
# Fondskorb und Faktor
def tafel(symbole=tuple(FONDS)) -> pd.DataFrame:
    """Kurse mit wieder angelegten Ausschüttungen, eine Spalte je Fonds, Ziffernfehler ersetzt."""
    d = pd.DataFrame({s: lies(s)["adj"] for s in symbole}).sort_index()
    for s, tage in FEHLERTAGE.items():
        for t in tage if s in d else ():
            i, k = d.index.get_indexer([pd.Timestamp(t)])[0], d.columns.get_loc(s)
            if 0 < i < len(d) - 1:
                d.iloc[i, k] = (d.iloc[i - 1, k] + d.iloc[i + 1, k]) / 2
    return d


def korb(t: pd.DataFrame) -> pd.Series:
    """Tagesrendite des Korbs in Dollar: Mittel aller Fonds mit Kurs heute und am Vortag."""
    return t.pct_change(fill_method=None).mean(axis=1, skipna=True).dropna()


def je_monat(x: pd.Series) -> pd.Series:
    return (1 + x).groupby(x.index.to_period("M")).prod() - 1


def faktor() -> pd.Series:
    x = lies("AQR_TSMOM")["faktor"]
    x.index = x.index.to_period("M")
    return x


def zins_monat(r: daten.Reihe) -> pd.Series:
    """Monatsertrag einer Geldmarkt-Reihe aus daten.py."""
    x = pd.Series(r.tr, index=daten.kalender(r.tage))
    return x.groupby(x.index.to_period("M")).last().pct_change().dropna()


def abschlag(korb_m: pd.Series, f: pd.Series, zins: pd.Series, von: str = AB_FONDS, bis: str = "2020-12") -> dict:
    """Faktor auf die Schwankung des Korbs bringen und den mittleren Abstand messen (je Monat, `jahr` und `fehler` in % pro Jahr)."""
    mehr, f = (korb_m - zins).loc[von:bis], f.loc[von:bis]
    k = float(mehr.std() / f.std())
    d = k * f - mehr
    return dict(k=k, monat=float(d.mean()), jahr=1200 * float(d.mean()), fehler=1200 * float(d.std() / len(d) ** 0.5), monate=len(d), gleichlauf=float(mehr.corr(f)),
                faktor_jahr=1200 * k * float(f.mean()), korb_jahr=1200 * float(mehr.mean()), schwankung=100 * float(mehr.std()) * 12 ** 0.5)


def _jahr_treffen(x: pd.Series, ziel: float) -> float:
    """Fester Betrag je Monat, um den x gesenkt werden muss, damit es im Jahr genau `ziel` (Bruchteil) bringt."""
    a, b = -0.2, 0.2
    for _ in range(80):
        m = (a + b) / 2
        if float((1 + x - m).prod() ** (12 / len(x)) - 1) > ziel:
            a = m
        else:
            b = m
    return m


def mehrertrag(R: dict, art: str = "streng", symbole=tuple(FONDS), extra: float = 0.0) -> tuple[pd.Series, dict]:
    """Mehrertrag des Trendfonds über den US-Geldmarkt je Monat, 1985-01 bis 2020-12: Nachbau bis 2009, danach der echte Korb.
    extra: zusätzlicher Abschlag in % pro Jahr auf den Nachbau (nur zum Abtasten)."""
    f, zins, k_m = faktor(), zins_monat(R["geldmarkt_us"]), je_monat(korb(tafel(symbole)))
    a = abschlag(k_m, f, zins)
    vor = slice("1985-01", str(pd.Period(AB_FONDS, "M") - 1))
    n = (a["k"] * f - a["monat"]).loc[vor]
    index = pd.Series(BARCLAY).loc[1985:pd.Period(AB_FONDS, "M").year - 1] / 100
    ziel = float((1 + index).prod() ** (1 / len(index)) - 1)
    if art == "streng":
        m = _jahr_treffen(n + zins.loc[vor], ziel)
        n, a["streng_jahr"] = n - m, a["jahr"] + 1200 * m
    elif art == "index":
        n = pd.concat([x - _jahr_treffen(x + zins.loc[x.index], index[j]) for j, x in n.groupby(n.index.year)])
    elif art != "auftrag":
        raise ValueError(art)
    a["index_jahr"], a["nachbau_jahr"] = 100 * ziel, 100 * float((1 + n + zins.loc[vor]).prod() ** (12 / len(n)) - 1)
    return pd.concat([n - extra / 1200, (k_m - zins).loc[AB_FONDS:"2020-12"]]), a


# ---------------------------------------------------------------------------
def kennzahlen_monat(x: pd.Series) -> str:
    e = np.cumprod(np.concatenate([[1.0], 1 + x.to_numpy()]))
    return f"{100 * (e[-1] ** (12 / len(x)) - 1):.2f} % im Jahr, Schwankung {100 * x.std() * 12 ** 0.5:.1f} %, größter Rücksetzer {100 * (e / np.maximum.accumulate(e) - 1).min():.1f} % (Monatsenden)"


def bericht(R: dict) -> list[str]:
    """Güte der Daten und Herkunft des Abschlags. Keine Taktik, nur die Reihen selbst, in Dollar."""
    t, zins, f = tafel(), zins_monat(R["geldmarkt_us"]), faktor()
    k_m = je_monat(korb(t))
    out = [f"Fondskorb: {t.shape[1]} Fonds, " + ", ".join(f"{s} ab {t[s].dropna().index[0].date()}" for s in t)]
    out += [f"Zahl der Fonds am Jahresende: " + ", ".join(f"{j}: {int(x.iloc[-1])}" for j, x in t.notna().sum(axis=1).groupby(t.index.year))]
    for von, bis in (("2010-01", "2020-12"), ("2010-01", "2012-12"), ("2013-01", "2020-12"), ("2011-01", "2019-12")):
        out.append(f"Korb {von} bis {bis}: {kennzahlen_monat(k_m.loc[von:bis])}, Mehrertrag über US-Geldmarkt {1200 * float((k_m - zins).loc[von:bis].mean()):.2f} % im Jahr")
    alle = je_monat(korb(tafel((*FONDS, *WEITERE))))
    out.append(f"Mit vier weiteren Fonds, 2010–2020: {kennzahlen_monat(alle.loc['2010-01':'2020-12'])}")
    out.append(f"Faktor 1985–2009: Mittel {1200 * float(f.loc['1985-01':'2009-12'].mean()):.1f} % im Jahr, Schwankung {100 * float(f.loc['1985-01':'2009-12'].std()) * 12 ** 0.5:.1f} %, vor Kosten")
    j = {}
    for art in ARTEN:
        m, a = mehrertrag(R, art)
        g = (m + zins.reindex(m.index))
        j[art] = 100 * ((1 + g).groupby(g.index.year).prod() - 1)
        x = m.loc["1985-01":"2009-12"]
        out.append(f"Nachbau „{art}“ 1985–2009: {kennzahlen_monat(g.loc['1985-01':'2009-12'])}, Mehrertrag {1200 * float(x.mean()):.2f} % im Jahr")
    out.append(f"Abschlag nach Auftrag: k = {a['k']:.3f}, {a['jahr']:.2f} % im Jahr (Standardfehler {a['fehler']:.2f}), Gleichlauf Korb/Faktor {a['gleichlauf']:.2f}, {a['monate']} Monate")
    out.append(f"Abschlag streng: {mehrertrag(R, 'streng')[1]['streng_jahr']:.2f} % im Jahr, Ziel Barclay CTA 1985–2009 {a['index_jahr']:.2f} % im Jahr")
    korb_j = 100 * ((1 + k_m).groupby(k_m.index.year).prod() - 1)
    out += ["", "| Jahr | Barclay CTA | SG CTA | Nachbau streng | Nachbau Auftrag | Fondskorb |", "|---|---|---|---|---|---|"]
    for y in range(1985, 2021):
        out.append(f"| {y} | {BARCLAY[y]:.1f} | {SG_CTA.get(y, float('nan')):.1f} | " + (f"{j['streng'][y]:.1f} | {j['auftrag'][y]:.1f} | " if y < 2010 else "| | ") + (f"{korb_j[y]:.1f} |" if y >= 2008 else "|"))
    return [x.replace("nan", "") for x in out]


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    holen()
    print("\n".join(bericht(daten.reihen())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
