"""Rohdaten für die Taktik-Suche: einmal abrufen, außerhalb des Repos ablegen, danach nur noch lesen.

Quellen
  a) Kerzen-Archiv (SQLite, nur lesend). Pfad: Umgebungsvariable KERZEN_DB, sonst ~/trading212-daten/kerzen.db
  b) Yahoo (yfinance, gebündelt, mit Pausen): lange Historien von Indizes, Zinsen, Anleihen, Gold, ETFs
  c) Deutsche Bundesbank (öffentliche Zeitreihen): Dollarkurs in DM seit 1948, Goldpreis in DM seit 1968,
     Dollarkurs in Euro seit 1999. FRED/OECD: deutscher Geldmarktzins (3 Monate) seit 1960, monatlich.
     Grund: Yahoo kennt den Dollarkurs erst ab 2003-12 und Gold erst ab 2000-08. Ohne c) gäbe es keine Rechnung
     aus Sicht eines deutschen Anlegers vor 2003 und Gold nur aus seinen besten Jahren.
  d) seit Suche 3 die Frühwarner: FRED BAA10Y (Risikoaufschlag von Firmenanleihen) und T10Y3M (Zinskurve), Yahoo ^VIX3M,
     dazu Tageskurse früherer S&P-500-Mitglieder von Yahoo, weil im Kerzen-Archiv nur die heutigen liegen (`titel_holen`)

Ablage von b) und c): Umgebungsvariable FORSCHUNG_DIR, sonst ~/trading212-daten/forschung/
Je Reihe eine Datei <Name>.csv.gz, dazu bestand.json (Quelle, Abruf, Zeitraum). Ein neuer Abruf löscht nichts:
die alte Datei wandert nach alt/<Zeitstempel>/.
Diese Datei kennt keinen Stichtag. Das Siegel (Schnitt ab 2021) sitzt in daten.py, niemand sonst liest hier.
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import pandas as pd

PAUSE_S = 6.0
STUECK = 12

YAHOO = [
    # Aktienindizes (Kursindizes ohne Dividende, außer ^GDAXI und ^SP500TR)
    "^GSPC", "^SP500TR", "^NDX", "^IXIC", "^GDAXI", "^FTSE", "^N225", "^HSI", "^FCHI", "^SSMI", "^AEX",
    # Zinsen und Schwankung
    "^IRX", "^FVX", "^TNX", "^TYX", "^VIX", "^VIX3M",
    # US-Anleihen, Gold, Währung, US-ETFs zum Abgleich
    "VUSTX", "VFITX", "TLT", "IEF", "GC=F", "GLD", "EURUSD=X", "QQQ", "SPY",
    # ETFs in Euro an Xetra
    "SXRV.DE", "SXR8.DE", "EUNL.DE", "EXS1.DE", "EXSA.DE", "XEON.DE", "4GLD.DE", "IS04.DE", "IUSM.DE", "EUNH.DE",
    # 2x-ETFs (nur für den Hebel-Anhang)
    "CL2.PA", "LQQ.PA",
]
BUNDESBANK = {
    "BBK_USDDEM": "D.USD.DEM.AA.AC.000",      # 1 USD = ... DM, Frankfurter Fixing, bis 1998-12-30
    "BBK_EURUSD": "D.USD.EUR.BB.AC.000",      # 1 EUR = ... USD, EZB-Referenzkurs, ab 1999-01-04
    "BBK_GOLDDEM": "D.XAU.DEM.EA.AC.C01",     # 1 kg Gold = ... DM, Frankfurter Fixing, 1968-06 bis 1998-12
}
FRED = {
    "FRED_GELDMARKT_DE": "IR3TIB01DEM156N",   # 3-Monats-Zins Deutschland (ab 1999 Euribor), Monatsmittel in %
    "FRED_BAA10Y": "BAA10Y",                  # Rendite von Firmenanleihen (Moody's Baa) minus 10-jährige US-Staatsanleihe, täglich ab 1986
    "FRED_T10Y3M": "T10Y3M",                  # US-Zinskurve: 10 Jahre minus 3 Monate, täglich ab 1982
}
TITEL_BIS = "2021-01-01"         # Kurse früherer Mitglieder nur bis hier: Was nicht auf der Platte liegt, kann vor dem Siegel niemand ansehen


def kerzen_db() -> Path:
    return Path(os.environ.get("KERZEN_DB") or Path.home() / "trading212-daten" / "kerzen.db")


def ordner() -> Path:
    return Path(os.environ.get("FORSCHUNG_DIR") or Path.home() / "trading212-daten" / "forschung")


def dateiname(symbol: str) -> str:
    return symbol.replace("^", "_").replace("=", "-") + ".csv.gz"


# ---------------------------------------------------------------------------
# Abruf
def _ablegen(name: str, df: pd.DataFrame, quelle: str, stempel: str) -> dict:
    p = ordner() / dateiname(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        alt = ordner() / "alt" / stempel
        alt.mkdir(parents=True, exist_ok=True)
        p.rename(alt / p.name)
    df.to_csv(p, index_label="datum", compression="gzip")
    return dict(quelle=quelle, geholt=stempel, zeilen=len(df), von=str(df.index[0].date()), bis=str(df.index[-1].date()))


def _yahoo(symbole: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    raw = yf.download(symbole, period="max", interval="1d", auto_adjust=False, actions=True, group_by="ticker",
                      progress=False, threads=True, timeout=40)
    out = {}
    for s in symbole:
        try:
            d = raw[s] if isinstance(raw.columns, pd.MultiIndex) else raw
        except KeyError:
            continue
        d = d.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Adj Close": "adj",
                              "Volume": "volume", "Dividends": "dividende"})
        d = d[[c for c in ("open", "high", "low", "close", "adj", "volume", "dividende") if c in d]]
        d = d.dropna(subset=["close"])
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        d = d[(d.index < pd.Timestamp.now().normalize()) & ~d.index.duplicated(keep="last")]
        if len(d):
            out[s] = d
    return out


def _http(url: str, accept: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": accept} if accept else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _bundesbank(key: str) -> pd.DataFrame:
    roh = _http(f"https://api.statistiken.bundesbank.de/rest/data/BBEX3/{key}",
                "application/vnd.bbk.data+csv;version=1.0.0").decode("utf-8-sig")
    d = pd.read_csv(io.StringIO(roh), sep=";", header=None, names=["d", "v", "f"], dtype=str)
    d = d[d.d.str.match(r"^\d{4}-\d\d-\d\d$", na=False)]
    v = pd.to_numeric(d.v.str.replace(",", ".", regex=False), errors="coerce")
    out = pd.DataFrame({"close": v.to_numpy()}, index=pd.to_datetime(d.d)).dropna()
    return out


def _fred(key: str) -> pd.DataFrame:
    d = pd.read_csv(io.BytesIO(_http(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={key}")))
    d.columns = ["d", "close"]
    d["close"] = pd.to_numeric(d["close"], errors="coerce")
    return d.assign(d=pd.to_datetime(d.d)).set_index("d").dropna()


def holen(neu: bool = False) -> dict:
    """Fehlende Reihen abrufen (neu=True: alle). Gibt den Bestand zurück."""
    b = bestand()
    stempel = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    fehler = []

    def fehlt(name):
        return neu or not (ordner() / dateiname(name)).exists()

    offen = [s for s in YAHOO if fehlt(s)]
    for i in range(0, len(offen), STUECK):
        teil = offen[i:i + STUECK]
        if i:
            time.sleep(PAUSE_S)
        try:
            daten = _yahoo(teil)
        except Exception as e:
            fehler.append(f"yahoo {teil[0]}…: {str(e)[:150]}")
            continue
        for s in teil:
            if s in daten:
                b[s] = _ablegen(s, daten[s], "yahoo", stempel)
            else:
                fehler.append(f"yahoo {s}: keine Daten")
        print(f"  Yahoo {i + len(teil)}/{len(offen)}", flush=True)
    for name, key, f, q in [(n, k, _bundesbank, "bundesbank") for n, k in BUNDESBANK.items()] + \
                           [(n, k, _fred, "fred") for n, k in FRED.items()]:
        if not fehlt(name):
            continue
        try:
            time.sleep(1.5)
            b[name] = _ablegen(name, f(key), f"{q}:{key}", stempel)
        except Exception as e:
            fehler.append(f"{q} {name}: {str(e)[:150]}")
    ordner().mkdir(parents=True, exist_ok=True)
    (ordner() / "bestand.json").write_text(json.dumps(b, indent=1, ensure_ascii=False), encoding="utf-8")
    for f in fehler:
        print("  FEHLER", f, flush=True)
    return b


def titel_holen(symbole: list[str]) -> dict:
    """Tageskurse und Ausschüttungen einzelner Aktien bis Ende 2020 holen, nur was noch nie versucht wurde. Titel, die Yahoo nicht mehr
    liefert, stehen danach in titel/fehlt.json. Gibt {"da": [...], "fehlt": [...]} zurück."""
    import logging
    import yfinance as yf
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    o = ordner() / "titel"
    o.mkdir(parents=True, exist_ok=True)
    liste = o / "fehlt.json"
    fehlt = json.loads(liste.read_text(encoding="utf-8")) if liste.exists() else {}
    offen = [s for s in symbole if s not in fehlt and not (o / dateiname(s)).exists()]
    for i in range(0, len(offen), 25):
        teil = offen[i:i + 25]
        time.sleep(2.0 if i else 0.0)
        raw = yf.download(teil, start="1990-01-01", end=TITEL_BIS, interval="1d", auto_adjust=False, actions=True, group_by="ticker", progress=False, threads=4)
        for s in teil:
            d = raw[s] if s in raw.columns.get_level_values(0) else pd.DataFrame(columns=["Close", "Dividends"])
            d = d.reindex(columns=["Close", "Dividends"]).dropna(subset=["Close"]).rename(columns={"Close": "close", "Dividends": "dividende"})
            if len(d):
                d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
                d.to_csv(o / dateiname(s), index_label="datum", compression="gzip")
            else:
                fehlt[s] = datetime.now().strftime("%Y-%m-%d")
        liste.write_text(json.dumps(fehlt, indent=0), encoding="utf-8")
        print(f"  frühere Mitglieder {i + len(teil)}/{len(offen)}", flush=True)
    return dict(da=[s for s in symbole if s not in fehlt], fehlt=[s for s in symbole if s in fehlt])


def lies_titel(symbol: str) -> pd.DataFrame | None:
    """Kurse eines früheren Mitglieds (Spalten close, dividende) oder None, wenn Yahoo nichts mehr hat."""
    p = ordner() / "titel" / dateiname(symbol)
    return pd.read_csv(p, index_col="datum", parse_dates=["datum"], compression="gzip").astype(float) if p.exists() else None


def bestand() -> dict:
    p = ordner() / "bestand.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


# ---------------------------------------------------------------------------
# Lesen (nur für daten.py)
def lies_forschung(symbol: str) -> pd.DataFrame:
    p = ordner() / dateiname(symbol)
    if not p.exists():
        raise FileNotFoundError(f"{symbol}: {p} fehlt. Erst abrufen: python -m sim.suche daten")
    d = pd.read_csv(p, index_col="datum", parse_dates=["datum"], compression="gzip")
    return d.astype(float)


def lies_archiv(symbol: str) -> pd.DataFrame:
    """Tageskerzen aus dem Kerzen-Archiv. Öffnet die Datenbank nur lesend."""
    p = kerzen_db()
    if not p.exists():
        raise FileNotFoundError(f"Kerzen-Archiv fehlt: {p} (Umgebungsvariable KERZEN_DB)")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=60)
    try:
        d = pd.read_sql("SELECT ts, open, high, low, close, volume FROM kerzen WHERE symbol=? AND intervall='1d' "
                        "AND quelle='yahoo' ORDER BY ts", con, params=[symbol])
    finally:
        con.close()
    if d.empty:
        raise KeyError(f"{symbol} ist nicht im Kerzen-Archiv")
    d.index = pd.to_datetime(d.pop("ts"), unit="s").dt.normalize()
    d.index.name = "datum"
    return d.astype(float)
