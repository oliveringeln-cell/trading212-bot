"""Gegenrechnung Kandidat A „H1 mit Schwankungs-Bremse“, nur nach Regeltext geschrieben.

Regel (kurz): Signal aus ^NDX-Tagesschluss. a = Anteil der Durchschnitte 50/150/200 (heutiger
Schluss zählt mit), die strikt unter dem Schluss liegen (0, 1/3, 2/3, 1). s = Std der letzten
20 Log-Renditen (n-1) x sqrt(252) x 100. Soll = a x min(1, 20/s).
Handel SXRV.DE an jedem Xetra-Tag zur Eröffnung mit dem Soll des letzten US-Schlusses vor diesem
Tag. Ist = Positionswert / Kontowert zum Handelskurs. Soll = 0: alles verkaufen. Sonst nur bei
|Soll - Ist| > 10 Punkten genau auf Soll. Kein frischer Eröffnungskurs (Volumen 0 oder Open ==
Vortagesschluss): zum Schluss handeln. 0,05 % je Kauf/Verkauf, Bargeld 0 %, Bruchteile.
Halber Einsatz: Soll / 2, Schwelle 5 Punkte.

Aufruf: python -m sim.gegen.kandidat_a [--neu]   (yfinance, Zwischenspeicher data/gegen_a/)
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

LAENGEN = (50, 150, 200)
FENSTER_S = 20
ZIEL_S = 20.0
KOSTEN = 0.0005
SXRV_AB = "2010-11-01"   # davor ist die Yahoo-Reihe von SXRV.DE fehlerhaft (siehe gegenrechnung-h1.md)
CACHE = Path(__file__).resolve().parents[2] / "data" / "gegen_a"


# ---------------------------------------------------------------- Daten
def lade(symbol: str, neu: bool = False) -> pd.DataFrame:
    """Tageskerzen unbereinigt (auto_adjust=False): Open, High, Low, Close, Volume."""
    CACHE.mkdir(parents=True, exist_ok=True)
    datei = CACHE / f"{symbol.replace('^', '_')}.csv"
    if datei.exists() and not neu:
        return pd.read_csv(datei, index_col=0, parse_dates=True)
    import yfinance as yf
    roh = yf.download(symbol, start="2010-01-01", interval="1d", auto_adjust=False,
                      actions=False, progress=False, threads=False)
    if isinstance(roh.columns, pd.MultiIndex):
        roh.columns = roh.columns.get_level_values(0)
    df = roh[["Open", "High", "Low", "Close", "Volume"]].copy()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index().dropna(subset=["Open", "Close"])
    df.to_csv(datei)
    return df


# ---------------------------------------------------------------- Signal
def signal(close: pd.Series) -> pd.DataFrame:
    """Je US-Tag: SMA50/150/200, a, s (in %/Jahr), Soll. Ohne vollen Vorlauf: NaN."""
    cols = {f"sma{n}": close.rolling(n, min_periods=n).mean() for n in LAENGEN}
    ueber = sum((close > cols[f"sma{n}"]).astype(float) for n in LAENGEN)
    a = (ueber / len(LAENGEN)).where(pd.concat(cols, axis=1).notna().all(axis=1))
    r = np.log(close / close.shift(1))
    s = r.rolling(FENSTER_S, min_periods=FENSTER_S).std(ddof=1) * math.sqrt(252) * 100
    cols.update(close=close, a=a, s=s, soll=a * np.minimum(1.0, ZIEL_S / s))
    out = pd.DataFrame(cols)
    return out


def soll_fuer_handelstage(sig: pd.DataFrame, handel_index: pd.DatetimeIndex) -> pd.DataFrame:
    """Für jeden Xetra-Tag d: Werte des letzten US-Schlusses mit Datum strikt vor d.
    (US-Schluss 22:00 MEZ am Tag t liegt nach der Xetra-Eröffnung am Tag t, vor der am t+1.)"""
    rechts = sig[["soll", "a", "s"]].dropna().copy()
    rechts["us_tag"] = rechts.index
    rechts = rechts.reset_index(drop=True)
    links = pd.DataFrame({"d": handel_index})
    m = pd.merge_asof(links, rechts, left_on="d", right_on="us_tag", allow_exact_matches=False)
    return m.set_index("d")


# ---------------------------------------------------------------- Simulation
@dataclass
class Ergebnis:
    kurve: pd.Series                 # Kontowert zum Schluss, Start 1,0
    kaeufe: int = 0
    verkaeufe: int = 0
    auftraege: list = field(default_factory=list)   # (Tag, "Kauf"/"Verkauf", Soll, Ist vorher, Kurs-Art)
    anteil: pd.Series | None = None  # investierter Anteil zum Schluss


def frisch(df: pd.DataFrame) -> pd.Series:
    """True, wenn der Eröffnungskurs frisch ist: Umsatz > 0 und Open != Vortagesschluss."""
    vortag = df["Close"].shift(1)
    return (df["Volume"] > 0) & (df["Open"] != vortag)


def simuliere(df: pd.DataFrame, soll: pd.Series, schwelle: float = 0.10,
              kosten: float = KOSTEN, schluss_regel: bool = True) -> Ergebnis:
    """df: Xetra-Kerzen des Zeitraums (Open, Close, Volume) plus Spalte 'frisch'.
    soll: je Tag das gültige Soll (Anteil 0..1). Start: 1,0 in bar.

    Kauf: Geld x wird ausgegeben, davon x*k/(1+k) Gebühr; Ziel ist, dass der Positionswert nach
    dem Kauf = Soll x Kontowert vor dem Auftrag ist. Verkauf: Erlös x Kurs x (1-k); Positionswert
    nach dem Verkauf = Soll x Kontowert vor dem Auftrag."""
    bar, stueck = 1.0, 0.0
    e = Ergebnis(kurve=pd.Series(dtype=float))
    werte, anteile = [], []
    for d, zeile in df.iterrows():
        z = float(soll.loc[d])
        if schluss_regel and not bool(zeile["frisch"]):
            p, art = float(zeile["Close"]), "Schluss"
        else:
            p, art = float(zeile["Open"]), "Eröffnung"
        konto = bar + stueck * p
        ist = stueck * p / konto
        if z <= 0.0:
            ziel_wert = 0.0 if stueck > 0 else None
        elif abs(z - ist) > schwelle + 1e-12:
            ziel_wert = z * konto
        else:
            ziel_wert = None
        if ziel_wert is not None:
            jetzt = stueck * p
            if ziel_wert > jetzt:
                kauf = ziel_wert - jetzt                    # Kurswert der neuen Anteile
                geld = kauf * (1 + kosten)
                if geld > bar:                              # Gebühr passt nicht mehr ganz
                    geld = bar
                    kauf = geld / (1 + kosten)
                bar -= geld
                stueck += kauf / p
                e.kaeufe += 1
                e.auftraege.append((d, "Kauf", z, ist, art))
            elif ziel_wert < jetzt:
                verkauf = jetzt - ziel_wert
                bar += verkauf * (1 - kosten)
                stueck -= verkauf / p
                if ziel_wert == 0.0:
                    stueck = 0.0
                e.verkaeufe += 1
                e.auftraege.append((d, "Verkauf", z, ist, art))
        c = float(zeile["Close"])
        wert = bar + stueck * c
        werte.append(wert)
        anteile.append(stueck * c / wert)
    e.kurve = pd.Series(werte, index=df.index)
    e.anteil = pd.Series(anteile, index=df.index)
    return e


def halten(df: pd.DataFrame, kosten: float = KOSTEN) -> Ergebnis:
    p0 = float(df["Open"].iloc[0]) if bool(df["frisch"].iloc[0]) else float(df["Close"].iloc[0])
    stueck = 1.0 / (1 + kosten) / p0
    return Ergebnis(kurve=df["Close"] * stueck, kaeufe=1)


# ---------------------------------------------------------------- Kennzahlen
def kennzahlen(kurve: pd.Series) -> dict:
    start, ende = kurve.index[0], kurve.index[-1]
    endwert = float(kurve.iloc[-1])
    tage = (ende - start).days
    jahre = tage / 365.25
    monate_kal = (ende.year - start.year) * 12 + (ende.month - start.month)  # Kalendermonate
    voll = pd.concat([pd.Series([1.0], index=[start - pd.Timedelta(days=1)]), kurve])
    dd = float((voll / voll.cummax() - 1).min())
    cagr = endwert ** (1 / jahre) - 1
    return {
        "von": start.date().isoformat(), "bis": ende.date().isoformat(),
        "endwert": endwert,
        "monat_tage": endwert ** (1 / (jahre * 12)) - 1,       # Monate = Tage/365,25*12
        "monat_kal": endwert ** (1 / monate_kal) - 1 if monate_kal else math.nan,
        "monate_tage": jahre * 12, "monate_kal": monate_kal,
        "cagr": cagr, "dd": dd, "calmar": cagr / abs(dd) if dd < 0 else math.inf,
    }


# ---------------------------------------------------------------- Läufe
def vorbereiten(ndx: pd.DataFrame, sx: pd.DataFrame):
    sig = signal(ndx["Close"])
    sx = sx[sx.index >= pd.Timestamp(SXRV_AB)]
    fr = frisch(sx)
    fr.iloc[0] = bool(sx["Volume"].iloc[0] > 0)   # erster Tag: kein Vortag zum Vergleich
    sx = sx.assign(frisch=fr)
    return sig, sx


def lauf(sig, sx, von, bis, halb=False, schluss_regel=True):
    teil = sx[(sx.index >= pd.Timestamp(von)) & (sx.index <= pd.Timestamp(bis))]
    z = soll_fuer_handelstage(sig, teil.index)
    if z["soll"].isna().any():
        raise ValueError("Soll ohne Vorlauf")
    soll = z["soll"] / 2 if halb else z["soll"]
    e = simuliere(teil, soll, schwelle=0.05 if halb else 0.10, schluss_regel=schluss_regel)
    return e, halten(teil), z


def _p(x, n=2):
    return f"{x*100:.{n}f} %".replace(".", ",")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    neu = "--neu" in argv
    ndx, sx_roh = lade("^NDX", neu), lade("SXRV.DE", neu)
    sig, sx = vorbereiten(ndx, sx_roh)
    print(f"Daten: ^NDX {ndx.index[0].date()}–{ndx.index[-1].date()} ({len(ndx)}), "
          f"SXRV.DE {sx.index[0].date()}–{sx.index[-1].date()} ({len(sx)}) ab {SXRV_AB}")
    nf = sx[~sx["frisch"]]
    print(f"Tage ohne frischen Eröffnungskurs: {len(nf)} "
          f"(Volumen 0: {int((sx['Volume'] == 0).sum())}); je Jahr: "
          + ", ".join(f"{j}:{n}" for j, n in nf.groupby(nf.index.year).size().items()))

    print("\nPrüfpunkte Signal:")
    print("| US-Schluss | ^NDX | SMA 50 / 150 / 200 | a | s | Soll |")
    for t in ["2012-12-31", "2020-02-28", "2020-03-16", "2020-12-29", "2026-12-22",
              "2026-12-23", "2026-12-24"]:
        r = sig.loc[t]
        print(f"| {t} | {r.close:.2f} | {r.sma50:.2f} / {r.sma150:.2f} / {r.sma200:.2f} | "
              f"{r.a:.3f} | {r.s:.1f} | {_p(r.soll, 1)} |")

    e, _, z = lauf(sig, sx, "2020-01-02", "2020-12-31")
    print(f"\nAblauf 2020 (Start leer 2020-01-02): {len(e.auftraege)} Aufträge "
          f"({e.kaeufe} Käufe, {e.verkaeufe} Verkäufe)")
    for d, art, soll, ist, kurs in e.auftraege[:12]:
        print(f"  {d.date()} {art:7s} auf {_p(soll, 1):>7s} (Ist vorher {_p(ist, 1)}, {kurs})")

    zeitraeume = [("2013-01-02", "2020-12-30"), ("2021-01-04", "2026-12-23")]
    print("\n| Lauf | Zeitraum | Ø Monat (Tage) | Ø Monat (Kal.-Monate) | Jahresrendite | "
          "größter Rücksetzer | Calmar | Käufe | Verkäufe | Ø investiert |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for von, bis in zeitraeume:
        for name, halb in [("A", False), ("A halb", True)]:
            e, ho, _ = lauf(sig, sx, von, bis, halb=halb)
            k = kennzahlen(e.kurve)
            print(f"| {name} | {k['von']}–{k['bis']} | {_p(k['monat_tage'], 3)} | "
                  f"{_p(k['monat_kal'], 3)} | {_p(k['cagr'], 1)} | {_p(k['dd'])} | "
                  f"{k['calmar']:.2f} | {e.kaeufe} | {e.verkaeufe} | {_p(e.anteil.mean(), 0)} |")
        k = kennzahlen(ho.kurve)
        print(f"| SXRV halten | {k['von']}–{k['bis']} | {_p(k['monat_tage'], 3)} | "
              f"{_p(k['monat_kal'], 3)} | {_p(k['cagr'], 1)} | {_p(k['dd'])} | "
              f"{k['calmar']:.2f} | 1 | 0 | 100 % |")
        e2, _, _ = lauf(sig, sx, von, bis, schluss_regel=False)
        k2 = kennzahlen(e2.kurve)
        print(f"| A ohne Schluss-Regel | {k2['von']}–{k2['bis']} | {_p(k2['monat_tage'], 3)} | "
              f"{_p(k2['monat_kal'], 3)} | {_p(k2['cagr'], 1)} | {_p(k2['dd'])} | "
              f"{k2['calmar']:.2f} | {e2.kaeufe} | {e2.verkaeufe} | |")

    e, _, z = lauf(sig, sx, "2021-01-04", "2026-12-23")
    print("\nLetzte Aufträge 2021–2026:")
    for d, art, soll, ist, kurs in e.auftraege[-4:]:
        print(f"  {d.date()} {art:7s} auf {_p(soll, 1):>7s} (Ist vorher {_p(ist, 1)}, {kurs})")
    letzt = sig.dropna().iloc[-1]
    print(f"Aktuelles Signal: US-Schluss {sig.dropna().index[-1].date()}: a={letzt.a:.3f}, "
          f"s={letzt.s:.1f}, Soll {_p(letzt.soll, 1)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
