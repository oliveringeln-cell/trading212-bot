"""Daten für die Taktik-Suche: geprüfte Reihen, vor dem Siegel abgeschnitten.

Wichtigste Regel: `reihen()` liefert NUR Kurse bis 2020-12-31. Alles ab SIEGEL_AB gibt es nur mit einem Schlüssel, und
den stellt allein `siegel.py` aus (einmal je Familie, mit vorher festgeschriebenem Kandidaten).
Einzige Ausnahme: `h1_gegenprobe()` für die schon bekannte Regel H1 (prüft, ob unser Rechner richtig rechnet).

Eine `Reihe` ist eine Anlage in ihrer Heimatwährung:
  tage    Datum als ganze Zahl (Tage seit 1970), nur Tage mit Kurs
  handel  Kurs, zu dem an diesem Tag gehandelt wird: die echte Eröffnung, sonst der SCHLUSS (siehe unten)
  close   Schlusskurs ohne Dividende (daraus entstehen Trend- und Schwankungs-Signale)
  div     Faktor je Tag für Dividenden oder Zinsen (1,0 = keine)

Echte Eröffnung? Alte Indexdaten haben oft keine: Yahoo schreibt dort den Vortagesschluss oder den Schluss hinein.
Ein „Kauf zur Eröffnung“ wäre dann heimlich ein Kauf zum Kurs des Signals. Deshalb gilt je Reihe und Kalenderjahr:
Ist an mehr als 5 % der Tage Eröffnung = Vortagesschluss, Eröffnung = Schluss oder leer, wird in diesem Jahr zum
nächsten SCHLUSS gehandelt (einen Tag nach dem Signal). Bei ETFs gilt das je Tag: Ohne Umsatz oder mit einer Eröffnung
genau auf dem Vortagesschluss wird zum Schluss gehandelt (2013–2020 an 1 bis 5 % der Tage, bei SXRV.DE 2013 an 37 %).

Dividenden
  S&P 500      ab 1988 echt (^SP500TR), vorher geschätzt je Jahrzehnt
  Nasdaq       ab 1999-03 echt (QQQ), vorher geschätzt
  DAX          im Index enthalten (Performance-Index)
  andere Indizes  geschätzt, fester Satz (DIV_SCHAETZUNG). Ohne Schätzung sähe „Halten“ zu schlecht aus.
  ETFs         echt (bereinigter Kurs von Yahoo). Lücke: IUSM.DE hat vor 2014, EUNH.DE vor 2013 keine Ausschüttung in den
               Daten, das macht Anleihen dort um rund 2 % pro Jahr zu schlecht (vorsichtig).
Zinsen
  Bargeld im Depot bringt 0 % (Suchregeln). „Geldmarkt“ ist eine eigene Anlage mit Kosten: vor den ETFs der deutsche
  3-Monats-Zins (Satz des Vormonats) bzw. US-Schatzwechsel, danach XEON.DE.
Anleihen vor den ETFs: US-Staatsanleihe mit 10 Jahren Laufzeit, aus der Rendite ^TNX nachgerechnet (jeden Tag neu
  bewertet, Zins eingerechnet). Damit gibt es Anleihen auch für die Zeit steigender Zinsen 1962–1981.
Gold: Frankfurter Fixing in DM bis 1998, ab 2000-08-30 Terminkontrakt GC=F. Dazwischen 20 Monate Lücke: nicht kaufbar.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from sim.suche import quellen

SIEGEL_AB = "2021-01-01"
DEM_JE_EUR = 1.95583
UNZEN_JE_KG = 32.1507466
GRENZE_EROEFFNUNG = 0.05         # Anteil unechter Eröffnungen je Jahr, ab dem zum Schluss gehandelt wird
SPRUNG_WARNUNG = 0.15

# Ziffernfehler in den Yahoo-Daten (ein Tag, sofort zurück): ersetzt durch die Mitte der Nachbartage
FEHLERTAGE = {
    "^GSPC": ["1931-01-07", "1935-04-16", "1935-05-16", "1935-08-16", "1936-09-16", "1938-10-10", "1961-04-17"],
    "^IXIC": ["1984-12-10"],
}
# Erst ab hier brauchbar (davor bei Yahoo in Dollar statt Euro)
START_AB = {"SXRV.DE": "2010-11-02", "SXR8.DE": "2010-11-02"}
# Aktienteilung, die Yahoo nicht zurückgerechnet hat: (erster Tag mit neuem Kurs, Teiler)
TEILUNG = {"LQQ.PA": ("2015-01-02", 200.0)}

# Geschätzte Dividendenrendite in % pro Jahr: (gilt ab, Satz). Aus dem Kopf bzw. gängigen Übersichten, gerundet.
DIV_SCHAETZUNG = {
    "sp500": [("1920-01-01", 4.7), ("1930-01-01", 5.4), ("1940-01-01", 6.0), ("1950-01-01", 5.1), ("1960-01-01", 3.3),
              ("1970-01-01", 4.2), ("1980-01-01", 4.4)],
    "nasdaq": [("1970-01-01", 2.0), ("1985-10-01", 0.3)],
    "ftse": [("1980-01-01", 3.8)],
    "nikkei": [("1960-01-01", 2.5), ("1980-01-01", 1.0), ("2000-01-01", 1.5)],
    "hsi": [("1980-01-01", 3.3)],
    "cac": [("1980-01-01", 3.0)],
    "smi": [("1980-01-01", 2.2)],
    "aex": [("1980-01-01", 3.2)],
}


@dataclass
class Reihe:
    name: str
    tage: np.ndarray
    handel: np.ndarray
    close: np.ndarray
    div: np.ndarray
    info: dict = field(default_factory=dict)

    @property
    def tr(self) -> np.ndarray:
        """Schluss mit wieder angelegten Dividenden bzw. Zinsen."""
        return self.close * np.cumprod(self.div)

    def bis(self, tag: int) -> "Reihe":
        """Alles nach `tag` physisch wegschneiden (Zukunftsblick-Test)."""
        n = int(np.searchsorted(self.tage, tag, side="right"))
        return Reihe(self.name, self.tage[:n], self.handel[:n], self.close[:n], self.div[:n], dict(self.info))


def tag(datum) -> int:
    return int(np.datetime64(pd.Timestamp(datum).date(), "D").astype(np.int64))


def datum(t) -> pd.Timestamp:
    return pd.Timestamp(np.datetime64(int(t), "D"))


def kalender(tage: np.ndarray) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(np.asarray(tage).astype("datetime64[D]"))


# ---------------------------------------------------------------------------
# Rohdaten säubern
def _sauber(symbol: str, d: pd.DataFrame) -> pd.DataFrame:
    d = d[(d["close"] > 0) & (d.index.dayofweek < 5)].sort_index()
    d = d[~d.index.duplicated(keep="last")].copy()
    if symbol in START_AB:
        d = d[d.index >= START_AB[symbol]].copy()
    if symbol in TEILUNG:
        ab, teiler = TEILUNG[symbol]
        d.loc[d.index < ab, [c for c in ("open", "high", "low", "close", "adj") if c in d]] /= teiler
    for f in FEHLERTAGE.get(symbol, []):
        i = d.index.get_indexer([pd.Timestamp(f)])[0]
        if 0 < i < len(d) - 1:
            neu = (d["close"].iloc[i - 1] + d["close"].iloc[i + 1]) / 2
            for s in ("open", "high", "low", "close"):
                if s in d:
                    d.iloc[i, d.columns.get_loc(s)] = neu
    return d


def eroeffnung_je_jahr(d: pd.DataFrame) -> pd.DataFrame:
    """Anteil unechter Eröffnungen je Kalenderjahr."""
    pc = d["close"].shift(1)
    o = d["open"]
    x = pd.DataFrame({"leer": ~(o > 0), "vortag": np.isclose(o, pc, rtol=1e-6), "schluss": np.isclose(o, d["close"], rtol=1e-6)},
                     index=d.index)
    return x.groupby(d.index.year).mean()


def _handelskurs(d: pd.DataFrame, je_tag: bool = False) -> tuple[np.ndarray, dict]:
    """Echte Eröffnung oder Schluss, siehe Kopf der Datei. Gibt den Kurs und die Einordnung je Jahr zurück."""
    c, o = d["close"].to_numpy(float), d["open"].to_numpy(float) if "open" in d else np.full(len(d), np.nan)
    if "open" not in d:
        return c.copy(), dict(eroeffnung="keine, Handel zum Schluss")
    ok = (o > 0) & (np.abs(o / c - 1) < 0.35)
    if not je_tag:
        a = eroeffnung_je_jahr(d)
        unecht = set(a.index[(a > GRENZE_EROEFFNUNG).any(axis=1)])
        ok &= ~np.isin(d.index.year, list(unecht))
        info = dict(eroeffnung="Handel zum Schluss in: " + (_jahre(unecht) or "keinem Jahr"))
    else:
        pc = np.concatenate([[np.nan], c[:-1]])
        ok &= ~np.isclose(o, pc, rtol=1e-6)             # alter Kurs: kennt den US-Handel von gestern Abend noch nicht
        info = dict(eroeffnung="echte Eröffnung, an Tagen ohne frischen Kurs Schluss")
    return np.where(ok, o, c), info


def _jahre(j) -> str:
    """{1928, 1929, 1935} -> '1928–1929, 1935'"""
    out, j = [], sorted(int(x) for x in j)
    while j:
        a = b = j.pop(0)
        while j and j[0] == b + 1:
            b = j.pop(0)
        out.append(str(a) if a == b else f"{a}–{b}")
    return ", ".join(out)


def _div_fest(tage: np.ndarray, saetze: list[tuple[str, float]]) -> np.ndarray:
    """Dividenden-Faktor je Tag aus einem geschätzten Jahressatz."""
    ab = np.array([tag(a) for a, _ in saetze])
    p = np.array([s for _, s in saetze]) / 100
    y = p[np.clip(np.searchsorted(ab, tage, side="right") - 1, 0, len(p) - 1)]
    dt = np.diff(tage, prepend=tage[0])
    return 1 + y * dt / 365.0


def _reihe(name: str, d: pd.DataFrame, div: np.ndarray | None = None, je_tag: bool = False) -> Reihe:
    t = d.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    h, info = _handelskurs(d, je_tag)
    if div is None:
        div = _div_fest(t, DIV_SCHAETZUNG[name]) if name in DIV_SCHAETZUNG else np.ones(len(d))
    if not (np.diff(t) > 0).all():
        raise ValueError(f"{name}: Tage nicht aufsteigend oder doppelt")
    return Reihe(name, t, h, d["close"].to_numpy(float), div, info)


def _asof(tage_ziel: np.ndarray, tage: np.ndarray, werte: np.ndarray) -> np.ndarray:
    """Letzter bekannter Wert an oder vor jedem Zieltag (vor Beginn: NaN)."""
    i = np.searchsorted(tage, tage_ziel, side="right") - 1
    return np.where(i >= 0, werte[np.maximum(i, 0)], np.nan)


# ---------------------------------------------------------------------------
# Rechnungen
def anleihe_aus_rendite(tage: np.ndarray, rendite_pct: np.ndarray, laufzeit: float = 10.0) -> np.ndarray:
    """Kursverlauf (mit Zinsen) einer Staatsanleihe, die jeden Tag wieder `laufzeit` Jahre hat.

    Jeden Tag: Zins für die vergangenen Tage zum gestrigen Satz, dazu die Kursänderung einer zum gestrigen Satz
    ausgegebenen Anleihe (halbjährlicher Kupon) beim heutigen Satz.
    """
    y = np.asarray(rendite_pct, float) / 100
    n = 2 * laufzeit
    y0, y1 = y[:-1], y[1:]
    q = (1 + y1 / 2) ** -n
    kurs = np.where(np.abs(y1) > 1e-9, y0 / np.where(np.abs(y1) > 1e-9, y1, 1) * (1 - q) + q, 1 + y0 * laufzeit)
    r = kurs - 1 + y0 * np.diff(tage) / 365.0
    return np.concatenate([[100.0], 100.0 * np.cumprod(1 + r)])


def geldmarkt_aus_zins(tage: np.ndarray, zins_pct: np.ndarray) -> np.ndarray:
    """Wert eines Geldmarkt-Kontos: Zinssatz des Vortags, Kalendertage/360."""
    z = np.asarray(zins_pct, float)[:-1] / 100
    return np.concatenate([[100.0], 100.0 * np.cumprod(1 + z * np.diff(tage) / 360.0)])


# ---------------------------------------------------------------------------
# Reihen bauen (roh: Funktion symbol -> DataFrame, damit Tests ohne Dateien auskommen)
def _baue(roh, bis: int) -> dict[str, Reihe]:
    def hol(symbol):
        d = _sauber(symbol, roh(symbol))
        return d[d.index <= datum(bis)]

    R: dict[str, Reihe] = {}
    # Aktienindizes
    sp = hol("^GSPC")
    t = sp.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    div = _div_fest(t, DIV_SCHAETZUNG["sp500"])
    tr = hol("^SP500TR")["close"].reindex(sp.index)
    echt = (tr / tr.shift(1) / (sp["close"] / sp["close"].shift(1))).to_numpy()
    div = np.where(np.isfinite(echt), echt, div)
    R["sp500"] = _reihe("sp500", sp, div)

    ix, nd = hol("^IXIC"), hol("^NDX")
    naht = nd.index[0]
    alt = ix[ix.index < naht].copy()
    f = nd["close"].iloc[0] / ix["close"].loc[naht]                # Nasdaq Composite auf das Niveau des Nasdaq-100 bringen
    alt[["open", "high", "low", "close"]] *= f
    na = pd.concat([alt, nd])
    t = na.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    div = _div_fest(t, DIV_SCHAETZUNG["nasdaq"])
    q = hol("QQQ")
    v = (q["adj"] / q["close"]).reindex(na.index)
    echt = (v / v.shift(1)).to_numpy()
    div = np.where(np.isfinite(echt), echt, div)
    R["nasdaq"] = _reihe("nasdaq", na, div)
    R["nasdaq"].info["naht"] = f"bis {naht.date()} Nasdaq Composite, danach Nasdaq-100"

    for name, s in (("dax", "^GDAXI"), ("ftse", "^FTSE"), ("nikkei", "^N225"), ("hsi", "^HSI"), ("cac", "^FCHI"),
                    ("smi", "^SSMI"), ("aex", "^AEX")):
        R[name] = _reihe(name, hol(s))

    # Währung: Euro je Dollar (vor 1999 über die DM)
    a, b = hol("BBK_USDDEM")["close"] / DEM_JE_EUR, 1 / hol("BBK_EURUSD")["close"]
    R["eur_je_usd"] = _reihe("eur_je_usd", pd.concat([a[a.index < b.index[0]], b]).to_frame("close"))
    fx = R["eur_je_usd"]

    # Gold in Euro je Unze, mit Lücke 1999-01 bis 2000-08
    a = hol("BBK_GOLDDEM")["close"] / DEM_JE_EUR / UNZEN_JE_KG
    g = hol("GC=F")["close"]
    g = g[g.index > a.index[-1]]
    tg = g.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    R["gold"] = _reihe("gold", pd.concat([a, pd.Series(g.to_numpy() * _asof(tg, fx.tage, fx.close), index=g.index)]).to_frame("close"))

    # Anleihen und Geldmarkt
    y = hol("^TNX")["close"]
    ty = y.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    R["anleihen"] = _reihe("anleihen", pd.Series(anleihe_aus_rendite(ty, y.to_numpy()), index=y.index).to_frame("close"))
    z = roh("^IRX")["close"]
    z = z[(z.index <= datum(bis)) & z.notna()]
    tz = z.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    R["geldmarkt_us"] = _reihe("geldmarkt_us", pd.Series(geldmarkt_aus_zins(tz, z.to_numpy()), index=z.index).to_frame("close"))
    m = roh("FRED_GELDMARKT_DE")["close"].dropna()
    m.index = m.index + pd.offsets.MonthBegin(1)                    # Monatsmittel gilt erst im Folgemonat
    m = m[m.index <= datum(bis)]
    wt = pd.bdate_range(m.index[0], min(m.index[-1] + pd.offsets.MonthEnd(0), datum(bis)))
    tm = wt.to_numpy().astype("datetime64[D]").astype(np.int64)
    zm = m.reindex(wt, method="ffill").to_numpy()
    R["geldmarkt_de"] = _reihe("geldmarkt_de", pd.Series(geldmarkt_aus_zins(tm, zm), index=wt).to_frame("close"))

    # ETFs in Euro (mit Ausschüttungen aus dem bereinigten Kurs)
    for s in ("SXRV.DE", "SXR8.DE", "EXS1.DE", "EXSA.DE", "4GLD.DE", "IUSM.DE", "IS04.DE", "EUNH.DE", "XEON.DE", "LQQ.PA"):
        d = hol(s)
        v = (d["adj"] / d["close"]).to_numpy()
        div = np.concatenate([[1.0], v[1:] / v[:-1]])
        div = np.where(np.isfinite(div) & (np.abs(div - 1) > 1e-6), div, 1.0)
        R[s] = _reihe(s, d, div, je_tag=True)
    return R


_CACHE: dict = {}


def reihen(schluessel=None) -> dict[str, Reihe]:
    """Alle Reihen bis 2020-12-31. Mit gültigem Schlüssel aus siegel.py bis heute."""
    bis = tag(SIEGEL_AB) - 1
    if schluessel is not None:
        from sim.suche import siegel
        siegel.pruefe_schluessel(schluessel)
        bis = tag("2100-01-01")
    if bis not in _CACHE:
        _CACHE[bis] = _baue(quellen.lies_forschung, bis)
    return _CACHE[bis]


def h1_gegenprobe() -> dict[str, pd.DataFrame]:
    """Rohkerzen von ^NDX (Archiv) und SXRV.DE bis heute, nur zum Nachrechnen der bekannten Regel H1."""
    return {"^NDX": quellen.lies_archiv("^NDX"), "SXRV.DE": quellen.lies_archiv("SXRV.DE")}


# ---------------------------------------------------------------------------
# Datenprüfung
def pruefbericht() -> list[dict]:
    """Eine Zeile je Rohreihe, nur Zeit vor dem Siegel (keine Kurse, nur Güte)."""
    out = []
    for s in list(quellen.YAHOO) + list(quellen.BUNDESBANK) + list(quellen.FRED):
        try:
            d = quellen.lies_forschung(s)
        except FileNotFoundError:
            out.append(dict(reihe=s, fehler="fehlt"))
            continue
        d = d[d.index < SIEGEL_AB]
        zins = s in ("^IRX", "^FVX", "^TNX", "^TYX", "^VIX", "^VIX3M") or s.startswith("FRED")
        if s in START_AB:
            d = d[d.index >= START_AB[s]]
        if d.empty:
            out.append(dict(reihe=s, fehler="keine Daten vor 2021"))
            continue
        lu = d.index.to_series().diff().dt.days
        z = dict(reihe=s, von=str(d.index[0].date()), tage=len(d), luecken_ueber_7_tage=int((lu > 7).sum()) if not s.startswith("FRED") else 0,
                 korrigiert=len(FEHLERTAGE.get(s, [])))
        if not zins:
            r = np.log(d["close"].where(d["close"] > 0)).diff()
            z["spruenge"] = [str(i.date()) for i in r.index[(r.abs() > SPRUNG_WARNUNG).to_numpy()]][:8]
        if "open" in d and not zins:
            a = eroeffnung_je_jahr(d)
            z["ohne_eroeffnung"] = _jahre(a.index[(a > GRENZE_EROEFFNUNG).any(axis=1)])
        out.append(z)
    return out


def technik_nach_siegel() -> list[dict]:
    """Nur Technik der versiegelten Zeit: Zahl der Tage, Lücken, Sprünge. Keine Kurse, keine Ergebnisse."""
    out = []
    for s in ("^NDX", "^GSPC", "^GDAXI", "SXRV.DE", "SXR8.DE", "EXS1.DE", "4GLD.DE", "IUSM.DE", "EUNH.DE", "XEON.DE", "LQQ.PA"):
        d = quellen.lies_forschung(s)
        d = d[d.index >= SIEGEL_AB]
        r = np.log(d["close"].where(d["close"] > 0)).diff().abs()
        lu = d.index.to_series().diff().dt.days
        out.append(dict(reihe=s, tage=len(d), bis=str(d.index[-1].date()), leer=int((~(d["close"] > 0)).sum()),
                        eroeffnung_leer=int((~(d["open"] > 0)).sum()), luecken_ueber_7_tage=int((lu > 7).sum()),
                        spruenge_ueber_12_prozent=int((r > 0.12).sum()), spruenge_ueber_30_prozent=int((r > 0.30).sum())))
    return out
