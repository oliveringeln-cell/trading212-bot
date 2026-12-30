"""Gegenrechnung H1 „Index-Trend in Dritteln“, nur nach Regeltext geschrieben.

Regel: Geld in drei Drittel. Drittel i ist investiert, solange der Tagesschluss über
dem SMA(n_i) der letzten n_i Schlüsse liegt (n = 50, 150, 200). Signal vom Schluss,
Handel zur nächsten Eröffnung. Nur das Drittel handeln, dessen Signal wechselt.
Kauf = ein Drittel des aktuellen Kontowerts, höchstens das vorhandene Geld.
Verkauf = ganze Position dieses Drittels. Kosten 0,05 % je Seite. Keine Zinsen.

Aufruf: python -m sim.gegen.h1   (lädt Kurse über yfinance, Zwischenspeicher data/gegen/)
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

LAENGEN = (50, 150, 200)
KOSTEN_SEITE = 0.0005  # 0,1 % je Rundreise
# SXRV.DE bei Yahoo: vor dem 2010-11-01 liegt das Kursniveau ~27 % daneben (Bruch gegen
# NDX/EURUSD, danach stabil), dazu Open=0 am 2010-09-20 und Lücken. Erst ab hier verwenden.
SXRV_AB = "2010-11-01"
CACHE = Path(__file__).resolve().parents[2] / "data" / "gegen"


# ---------------------------------------------------------------- Daten
def lade(symbol: str, neu: bool = False) -> pd.DataFrame:
    """Tageskerzen (Open, Close), unbereinigt. Index = Handelstag (date, ohne Zeitzone)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    datei = CACHE / f"{symbol.replace('^', '_')}.csv"
    if datei.exists() and not neu:
        df = pd.read_csv(datei, index_col=0, parse_dates=True)
        return df
    df = None
    try:
        import yfinance as yf
        roh = yf.download(symbol, start="1985-01-01", interval="1d", auto_adjust=False,
                          actions=False, progress=False, threads=False)
        if isinstance(roh.columns, pd.MultiIndex):
            roh.columns = roh.columns.get_level_values(0)
        if len(roh):
            df = roh[["Open", "High", "Low", "Close"]].copy()
    except Exception as e:  # noqa: BLE001
        print(f"yfinance-Fehler {symbol}: {e}", file=sys.stderr)
    if df is None or df.empty:
        df = _lade_chart_api(symbol)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index().dropna(subset=["Open", "Close"])
    df.to_csv(datei)
    return df


def _lade_chart_api(symbol: str) -> pd.DataFrame:
    import httpx
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    r = httpx.get(url, params={"period1": 473385600, "period2": 4102444800, "interval": "1d"},
                  headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    idx = pd.to_datetime(res["timestamp"], unit="s")
    return pd.DataFrame({"Open": q["open"], "High": q["high"], "Low": q["low"],
                         "Close": q["close"]}, index=idx)


def signale(close: pd.Series, laengen=LAENGEN) -> pd.DataFrame:
    """True = Schluss über SMA(n). Ohne volle n Werte: NaN (kein Signal)."""
    out = {}
    for n in laengen:
        sma = close.rolling(n, min_periods=n).mean()
        s = (close > sma).astype(float)
        s[sma.isna()] = float("nan")
        out[n] = s
    return pd.DataFrame(out, index=close.index)


# ---------------------------------------------------------------- Simulation
@dataclass
class Ergebnis:
    kurve: pd.Series        # Kontowert zum Schluss jedes Tages, Start 1.0
    kaeufe: int
    verkaeufe: int
    kosten: float           # Summe Gebühren (Kontowährung, Startkapital 1)
    anteil_investiert: float  # Ø investierter Anteil (Positionswert / Konto, zum Schluss)


def simuliere(opens: pd.Series, closes: pd.Series, gewuenscht: pd.DataFrame,
              kosten_seite: float = KOSTEN_SEITE) -> Ergebnis:
    """gewuenscht.loc[d, i] = Zielzustand des Drittels i für die Eröffnung am Tag d
    (also schon um einen Tag verschoben: Signal vom vorigen Schluss). NaN = kein Signal → aus.

    Startet mit Konto 1,0 in bar. Ein Drittel wird gehandelt, wenn Ziel != gehalten.
    Reihenfolge je Eröffnung: erst Verkäufe, dann Käufe (Kontowert vor allen Orders)."""
    spalten = list(gewuenscht.columns)
    einheiten = {c: 0.0 for c in spalten}
    bar = 1.0
    kaeufe = verkaeufe = 0
    kosten = 0.0
    werte, invest = [], []
    for d in opens.index:
        o = float(opens[d])
        ziel = {c: (gewuenscht.at[d, c] == 1.0) for c in spalten}
        konto = bar + sum(einheiten.values()) * o
        for c in spalten:  # Verkäufe
            if einheiten[c] > 0 and not ziel[c]:
                brutto = einheiten[c] * o
                gebuehr = brutto * kosten_seite
                bar += brutto - gebuehr
                kosten += gebuehr
                einheiten[c] = 0.0
                verkaeufe += 1
        for c in spalten:  # Käufe
            if einheiten[c] == 0 and ziel[c]:
                betrag = min(konto / 3.0, bar)          # inkl. Gebühr, höchstens vorhandenes Geld
                if betrag <= 0:
                    continue
                gebuehr = betrag * kosten_seite / (1 + kosten_seite)
                netto = betrag - gebuehr
                einheiten[c] = netto / o
                bar -= betrag
                kosten += gebuehr
                kaeufe += 1
        cl = float(closes[d])

        pos = sum(einheiten.values()) * cl
        werte.append(bar + pos)
        invest.append(pos / (bar + pos))
    kurve = pd.Series(werte, index=opens.index)
    return Ergebnis(kurve, kaeufe, verkaeufe, kosten, sum(invest) / len(invest))


def halten(opens: pd.Series, closes: pd.Series, kosten_seite: float = KOSTEN_SEITE) -> Ergebnis:
    einheiten = (1.0 - kosten_seite / (1 + kosten_seite)) / float(opens.iloc[0])
    kurve = closes * einheiten
    return Ergebnis(kurve, 1, 0, kosten_seite / (1 + kosten_seite), 1.0)


# ---------------------------------------------------------------- Kennzahlen
def kennzahlen(e: Ergebnis) -> dict:
    k = e.kurve
    start, ende = k.index[0], k.index[-1]
    jahre = (ende - start).days / 365.25
    endwert = float(k.iloc[-1])
    cagr = endwert ** (1 / jahre) - 1
    monat = endwert ** (1 / (12 * jahre)) - 1
    voll = pd.concat([pd.Series([1.0], index=[start - pd.Timedelta(days=1)]), k])
    dd = float((voll / voll.cummax() - 1).min())
    jahresende = k.groupby(k.index.year).last()
    vorher = jahresende.shift(1).fillna(1.0)   # erstes Jahr gegen Startwert 1,0
    jr = jahresende / vorher - 1
    return {
        "von": start.date().isoformat(), "bis": ende.date().isoformat(),
        "jahre": jahre, "gesamt": endwert - 1, "monat": monat, "cagr": cagr, "dd": dd,
        "calmar": cagr / abs(dd) if dd < 0 else math.inf,
        "kaeufe": e.kaeufe, "verkaeufe": e.verkaeufe, "kosten": e.kosten,
        "invest": e.anteil_investiert,
        "jahre_plus": int((jr > 0).sum()), "jahre_n": int(len(jr)),
        "jahresrenditen": {int(j): float(r) for j, r in jr.items()},
    }


# ---------------------------------------------------------------- Läufe
def lauf_einzeln(df: pd.DataFrame, von: str, bis: str | None) -> tuple[dict, dict]:
    """Signal und Handel auf derselben Reihe."""
    sig = signale(df["Close"])
    ziel = sig.shift(1)                       # Signal vom Schluss gestern → Eröffnung heute
    maske = (df.index >= pd.Timestamp(von)) & ((df.index <= pd.Timestamp(bis)) if bis else True)
    teil = df[maske]
    z = ziel[maske]
    if z.iloc[0].isna().any():
        raise ValueError(f"zu wenig Vorlauf vor {von}")
    h1 = simuliere(teil["Open"], teil["Close"], z)
    ho = halten(teil["Open"], teil["Close"])
    return kennzahlen(h1), kennzahlen(ho)


def ziel_aus_fremdsignal(signal_df: pd.DataFrame, handel_index: pd.DatetimeIndex) -> pd.DataFrame:
    """Für jeden Handelstag d (Xetra) das letzte Signal mit US-Datum < d.
    US-Schluss am Tag t (22:00 MEZ) liegt vor der Xetra-Eröffnung am Tag t+1 (9:00),
    aber nach der Xetra-Eröffnung am Tag t → strikt kleiner."""
    sig = signale(signal_df["Close"]).dropna()
    links = pd.DataFrame({"d": handel_index})
    rechts = sig.reset_index().rename(columns={sig.index.name or "index": "t"})
    rechts = rechts.rename(columns={rechts.columns[0]: "t"})
    m = pd.merge_asof(links, rechts, left_on="d", right_on="t", allow_exact_matches=False)
    out = m.set_index("d")[list(LAENGEN)]
    out.index.name = None
    return out


def lauf_fremd(signal_df: pd.DataFrame, handel_df: pd.DataFrame, von: str, bis: str | None):
    maske = (handel_df.index >= pd.Timestamp(von)) & (
        (handel_df.index <= pd.Timestamp(bis)) if bis else True)
    teil = handel_df[maske]
    z = ziel_aus_fremdsignal(signal_df, teil.index)
    if z.iloc[0].isna().any():
        raise ValueError("Fremdsignal ohne Vorlauf")
    h1 = simuliere(teil["Open"], teil["Close"], z)
    ho = halten(teil["Open"], teil["Close"])
    return kennzahlen(h1), kennzahlen(ho)


def datencheck(df: pd.DataFrame, name: str) -> list[str]:
    hinweise = []
    gleich = (df["Open"] == df["Close"]) & (df["High"] == df["Low"])
    if gleich.sum():
        hinweise.append(f"{name}: {int(gleich.sum())} Tage mit Open=Close=High=Low "
                        f"(zuletzt {df.index[gleich][-1].date()})")
    null = (df["Open"] <= 0).sum()
    if null:
        hinweise.append(f"{name}: {int(null)} Tage mit Open <= 0")
    sprung = (df["Open"] / df["Close"].shift(1) - 1).abs()
    gross = sprung[sprung > 0.15]
    if len(gross):
        hinweise.append(f"{name}: {len(gross)} Eröffnungs-Sprünge > 15 % gg. Vortagesschluss: "
                        + ", ".join(f"{d.date()} {v:+.0%}" for d, v in gross.head(5).items()))
    lücke = df.index.to_series().diff().dt.days
    if (lücke > 7).any():
        hinweise.append(f"{name}: Datenlücken > 7 Tage: "
                        + ", ".join(str(d.date()) for d in lücke[lücke > 7].index[:5]))
    return hinweise


def _fmt(k: dict) -> str:
    return (f"| {k['von']}–{k['bis']} | {k['monat']*100:.2f} % | {k['cagr']*100:.1f} % | "
            f"{k['dd']*100:.1f} % | {k['calmar']:.2f} | {k['verkaeufe']} ({k['kaeufe']} Käufe) | "
            f"{k['jahre_plus']}/{k['jahre_n']} | {k['gesamt']*100:+.0f} % | {k['invest']*100:.0f} % |")


KOPF = ("| Lauf | Zeitraum | Ø/Monat geom. | Jahresrendite | größter Rücksetzer | Calmar | "
        "Trades (abgeschl.) | Jahre im Plus | gesamt | Ø investiert |\n"
        "|---|---|---|---|---|---|---|---|---|---|")


def main(argv=None) -> int:
    neu = "--neu" in (argv or sys.argv[1:])
    ndx = lade("^NDX", neu)
    sx = lade("SXRV.DE", neu)
    zeilen = []
    for h in datencheck(ndx, "^NDX") + datencheck(sx, "SXRV.DE"):
        print("Datencheck:", h)
    sx = sx[sx.index >= pd.Timestamp(SXRV_AB)]
    print(f"^NDX {ndx.index[0].date()}–{ndx.index[-1].date()} ({len(ndx)} Tage); "
          f"SXRV.DE {sx.index[0].date()}–{sx.index[-1].date()} ({len(sx)} Tage)")

    def zeile(name, k):
        zeilen.append(f"| {name} " + _fmt(k))

    for von, bis in [("2000-01-01", "2011-12-31"), ("2012-01-01", "2020-12-31"), ("2021-01-01", None)]:
        a, b = lauf_einzeln(ndx, von, bis)
        zeile("^NDX H1", a)
        zeile("^NDX Halten", b)
    # SXRV.DE: erster Tag mit vollem SMA200-Vorlauf
    sig_sx = signale(sx["Close"]).dropna()
    sx_start = sig_sx.index[0] + pd.Timedelta(days=1)
    for von, bis in [(str(sx_start.date()), None), ("2012-01-01", "2020-12-31"),
                     ("2021-01-01", None)]:
        try:
            a, b = lauf_einzeln(sx, von, bis)
        except ValueError as e:
            print(f"SXRV {von}: {e}")
            continue
        zeile("SXRV H1", a)
        zeile("SXRV Halten", b)
    for von, bis in [(str(sx.index[0].date()), None), ("2012-01-01", "2020-12-31"),
                     ("2021-01-01", None)]:
        try:
            a, b = lauf_fremd(ndx, sx, von, bis)
        except ValueError as e:
            print(f"Fremd {von}: {e}")
            continue
        zeile("NDX→SXRV H1", a)
        zeile("NDX→SXRV Halten", b)
    print(KOPF)
    print("\n".join(zeilen))
    # Jahresrenditen ^NDX ab 2000 (H1 und Halten, durchgehend ein Konto)
    a, b = lauf_einzeln(ndx, "2000-01-01", None)
    print("\nJahresrenditen ^NDX, ein Konto ab 2000 (H1 / Halten):")
    for j in a["jahresrenditen"]:
        print(f"  {j}: {a['jahresrenditen'][j]*100:+.1f} % / {b['jahresrenditen'][j]*100:+.1f} %")
    # doppelte Kosten als Info
    print("\nDoppelte Kosten (0,1 % je Seite):")
    for von, bis in [("2012-01-01", "2020-12-31"), ("2021-01-01", None)]:
        sig = signale(ndx["Close"]).shift(1)
        m = (ndx.index >= pd.Timestamp(von)) & ((ndx.index <= pd.Timestamp(bis)) if bis else True)
        e = simuliere(ndx["Open"][m], ndx["Close"][m], sig[m], kosten_seite=0.001)
        print("| ^NDX H1 2× " + _fmt(kennzahlen(e)))
        m = (sx.index >= pd.Timestamp(von)) & ((sx.index <= pd.Timestamp(bis)) if bis else True)
        z = ziel_aus_fremdsignal(ndx, sx.index[m])
        e = simuliere(sx["Open"][m], sx["Close"][m], z, kosten_seite=0.001)
        print("| NDX→SXRV H1 2× " + _fmt(kennzahlen(e)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
