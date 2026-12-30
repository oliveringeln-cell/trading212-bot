"""Gegenrechnung Kandidat D „Geteiltes Konto“, nur nach dem Regeltext in taktik-suche-2.md.

Regel (kurz): 70 % nach Kandidat A (Soll A aus ^NDX, siehe kandidat_a.py), 30 % Rotation.
Rotation am ersten Handelstag jedes Monats aus den Werten (Adj Close) bis zum Handelstag davor:
Stärke = Wert / Wert 126 Handelstage früher - 1 je ETF (SXRV, SXR8, EXS1, 4GLD, IUSM),
zugelassen nur bei Wert strikt über dem Durchschnitt der letzten 200 Werte. Die zwei stärksten
zugelassenen bekommen je 15 %. Freier Platz: XEON, wenn dessen Wert über 63 Handelstage um mehr
als 0,1 % stieg, sonst bar. Soll SXRV = 0,7 x Soll A (+ 15 %, wenn SXRV einen Platz hat).
Handelstag = Tag, an dem die fünf ETFs (ohne XEON) einen Schluss haben. Jeden Handelstag zur
Eröffnung: Soll 0 -> alles verkaufen, sonst nur bei |Soll - Ist| > 5 Punkten genau auf Soll.
Erst Verkäufe, dann Käufe (bei Geldmangel alle Käufe im gleichen Verhältnis gekürzt).
Kein frischer Eröffnungskurs (leer oder = Vortagesschluss): zum Schluss. 0,05 % je Auftrag.
Halber Einsatz: alle Soll / 2, Schwelle 2,5 Punkte.

Aufruf: python -m sim.gegen.kandidat_d [--neu]   (yfinance, Zwischenspeicher data/gegen_d/)
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from sim.gegen.kandidat_a import SXRV_AB, kennzahlen, signal, soll_fuer_handelstage

ETFS = ("SXRV.DE", "SXR8.DE", "EXS1.DE", "4GLD.DE", "IUSM.DE")
GELD = "XEON.DE"
ALLE = ETFS + (GELD,)
ANTEIL_A = 0.70
PLATZ = 0.15
PLAETZE = 2
STAERKE_N = 126
SMA_N = 200
GELD_N = 63
GELD_MIN = 0.001
SCHWELLE = 0.05
KOSTEN = 0.0005
CACHE = Path(__file__).resolve().parents[2] / "data" / "gegen_d"


# ---------------------------------------------------------------- Daten
def lade(symbol: str, neu: bool = False) -> pd.DataFrame:
    """Tageskerzen unbereinigt plus Adj Close."""
    CACHE.mkdir(parents=True, exist_ok=True)
    datei = CACHE / f"{symbol.replace('^', '_')}.csv"
    if datei.exists() and not neu:
        return pd.read_csv(datei, index_col=0, parse_dates=True)
    import yfinance as yf
    roh = yf.download(symbol, start="2010-01-01", interval="1d", auto_adjust=False,
                      actions=False, progress=False, threads=False)
    if isinstance(roh.columns, pd.MultiIndex):
        roh.columns = roh.columns.get_level_values(0)
    roh.index = pd.to_datetime(roh.index).tz_localize(None).normalize()
    roh = roh[~roh.index.duplicated(keep="last")].sort_index()
    roh.to_csv(datei)
    return roh


@dataclass
class Markt:
    tage: pd.DatetimeIndex          # Handelstage
    wert: pd.DataFrame              # Adj Close je ETF (Schluss, mit Ausschüttungen)
    preis: pd.DataFrame             # Handelskurs je ETF, bereinigt (Eröffnung oder Schluss)
    frisch: pd.DataFrame            # True = zur Eröffnung gehandelt


def baue_markt(roh: dict[str, pd.DataFrame], ab: str = SXRV_AB) -> Markt:
    closes = pd.DataFrame({s: roh[s]["Close"] for s in ETFS})
    tage = closes.dropna().index
    tage = tage[tage >= pd.Timestamp(ab)]
    wert, preis, frisch = {}, {}, {}
    for s in ALLE:
        df = roh[s].dropna(subset=["Close"])
        faktor = df["Adj Close"] / df["Close"]
        vortag = df["Close"].shift(1)
        fr = df["Open"].notna() & (df["Open"] > 0) & (df["Open"] != vortag)
        offen = df["Open"] * faktor
        w = df["Adj Close"].reindex(tage)
        f = fr.reindex(tage).fillna(False).astype(bool)
        if w.isna().any():                         # nur XEON kann an Handelstagen fehlen
            w = w.ffill()
        wert[s] = w
        frisch[s] = f
        preis[s] = offen.reindex(tage).where(f, w)
    return Markt(tage, pd.DataFrame(wert), pd.DataFrame(preis), pd.DataFrame(frisch))


# ---------------------------------------------------------------- Soll
def rotation(m: Markt) -> pd.DataFrame:
    """Je Handelstag die Plätze der Rotation (Anteil je ETF inkl. XEON), gültig ab dem ersten
    Handelstag eines Monats bis zum nächsten. Vor ausreichender Vorgeschichte: NaN."""
    w = m.wert
    t = m.tage
    erster = pd.Series(t.to_period("M"), index=t)
    erster = erster != erster.shift(1)
    zeilen, info = [], {}
    stand = None
    for i, d in enumerate(t):
        if erster.iloc[i] and i - 1 - max(STAERKE_N, SMA_N - 1) >= 0:
            j = i - 1
            staerke, zug = {}, []
            for s in ETFS:
                st = w[s].iloc[j] / w[s].iloc[j - STAERKE_N] - 1
                sma = w[s].iloc[j - SMA_N + 1: j + 1].mean()
                staerke[s] = st
                if w[s].iloc[j] > sma:
                    zug.append(s)
            zug.sort(key=lambda s: staerke[s], reverse=True)
            gewaehlt = zug[:PLAETZE]
            stand = {s: 0.0 for s in ALLE}
            for s in gewaehlt:
                stand[s] = PLATZ
            frei = PLAETZE - len(gewaehlt)
            g = w[GELD].iloc[j] / w[GELD].iloc[j - GELD_N] - 1
            if frei and g > GELD_MIN:
                stand[GELD] = PLATZ * frei
            info[d] = {"zugelassen": {s: staerke[s] for s in zug}, "geld": g}
        zeilen.append(dict(stand) if stand else {s: np.nan for s in ALLE})
    out = pd.DataFrame(zeilen, index=t)
    out.attrs["info"] = info
    return out


def soll_gesamt(m: Markt, sig: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    rot = rotation(m)
    z = soll_fuer_handelstage(sig, m.tage)
    soll_a = z["soll"]
    soll = rot.copy()
    soll["SXRV.DE"] = ANTEIL_A * soll_a + rot["SXRV.DE"]
    soll.attrs["info"] = rot.attrs["info"]
    return soll, soll_a


# ---------------------------------------------------------------- Simulation
@dataclass
class Ergebnis:
    kurve: pd.Series
    kaeufe: int = 0
    verkaeufe: int = 0
    auftraege: list = field(default_factory=list)   # (Tag, ETF, Art, Soll, Ist vorher, Kursart)
    anteile: pd.DataFrame | None = None


def simuliere(m: Markt, soll: pd.DataFrame, von, bis, schwelle=SCHWELLE, kosten=KOSTEN,
              faktor=1.0) -> Ergebnis:
    tage = m.tage[(m.tage >= pd.Timestamp(von)) & (m.tage <= pd.Timestamp(bis))]
    if soll.loc[tage].isna().any().any():
        raise ValueError("Soll ohne Vorlauf")
    bar = 1.0
    st = {s: 0.0 for s in ALLE}
    e = Ergebnis(kurve=pd.Series(dtype=float))
    werte, anteile = [], []
    for d in tage:
        p = {s: float(m.preis.at[d, s]) for s in ALLE}
        konto = bar + sum(st[s] * p[s] for s in ALLE)
        ziele = {}
        for s in ALLE:
            z = float(soll.at[d, s]) * faktor
            ist = st[s] * p[s] / konto
            if z <= 0.0:
                if st[s] > 0:
                    ziele[s] = (0.0, z, ist)
            elif abs(z - ist) > schwelle + 1e-12:
                ziele[s] = (z * konto, z, ist)
        art = lambda s: "Eröffnung" if bool(m.frisch.at[d, s]) else "Schluss"
        # Richtung vor dem ersten Auftrag festlegen (sonst erzeugt Rundung Schein-Käufe)
        kaeufe = {s: zw - st[s] * p[s] for s, (zw, _, _) in ziele.items() if zw > st[s] * p[s]}
        # Verkäufe
        for s, (zw, z, ist) in ziele.items():
            jetzt = st[s] * p[s]
            if s not in kaeufe and zw < jetzt:
                bar += (jetzt - zw) * (1 - kosten)
                st[s] = 0.0 if zw == 0.0 else zw / p[s]
                e.verkaeufe += 1
                e.auftraege.append((d, s, "Verkauf", z, ist, art(s)))
        # Käufe, bei Geldmangel gleichmäßig gekürzt
        bedarf = sum(k * (1 + kosten) for k in kaeufe.values())
        q = min(1.0, bar / bedarf) if bedarf > 0 else 1.0
        for s, k in kaeufe.items():
            k *= q
            bar -= k * (1 + kosten)
            st[s] += k / p[s]
            e.kaeufe += 1
            _, z, ist = ziele[s]
            e.auftraege.append((d, s, "Kauf", z, ist, art(s)))
        bar = max(bar, 0.0)
        c = {s: float(m.wert.at[d, s]) for s in ALLE}
        wert = bar + sum(st[s] * c[s] for s in ALLE)
        werte.append(wert)
        anteile.append({s: st[s] * c[s] / wert for s in ALLE})
    e.kurve = pd.Series(werte, index=tage)
    e.anteile = pd.DataFrame(anteile, index=tage)
    return e


def halten(m: Markt, von, bis, s="SXRV.DE", kosten=KOSTEN) -> pd.Series:
    tage = m.tage[(m.tage >= pd.Timestamp(von)) & (m.tage <= pd.Timestamp(bis))]
    stueck = 1.0 / (1 + kosten) / float(m.preis.at[tage[0], s])
    return m.wert.loc[tage, s] * stueck


# ---------------------------------------------------------------- Ausgabe
KURZ = {"SXRV.DE": "SXRV", "SXR8.DE": "SXR8", "EXS1.DE": "EXS1", "4GLD.DE": "4GLD",
        "IUSM.DE": "IUSM", "XEON.DE": "XEON"}


def _p(x, n=1):
    return f"{x*100:.{n}f} %".replace(".", ",")


def soll_text(zeile: pd.Series) -> str:
    teile = [f"{KURZ[s]} {_p(zeile[s])}" for s in ALLE if zeile[s] > 1e-12]
    rest = 1 - zeile.sum()
    if rest > 1e-9:
        teile.append(f"Rest bar ({_p(rest)})")
    return ", ".join(teile)


def lade_alles(neu=False):
    roh = {s: lade(s, neu) for s in ("^NDX",) + ALLE}
    m = baue_markt(roh)
    sig = signal(roh["^NDX"]["Close"])
    return roh, m, sig


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    roh, m, sig = lade_alles("--neu" in argv)
    soll, soll_a = soll_gesamt(m, sig)
    info = soll.attrs["info"]
    print(f"Handelstage {m.tage[0].date()}–{m.tage[-1].date()} ({len(m.tage)})")
    print("Tage ohne frischen Eröffnungskurs je ETF: "
          + ", ".join(f"{KURZ[s]} {int((~m.frisch[s]).sum())}" for s in ALLE))

    print("\nPrüfpunkte:\n| Handelstag (Schluss davor) | Soll A | Stärke zugelassen | Soll |")
    for d in ["2013-01-02", "2020-03-02", "2020-04-01", "2020-12-01"]:
        d = pd.Timestamp(d)
        i = m.tage.get_loc(d)
        zug = ", ".join(f"{KURZ[s]} {_p(v)}" for s, v in info[d]["zugelassen"].items())
        print(f"| {d.date()} ({m.tage[i-1].date()}) | {_p(soll_a[d])} | {zug} | "
              f"{soll_text(soll.loc[d])} | XEON 63 T. {_p(info[d]['geld'], 2)}")

    e = simuliere(m, soll, "2020-01-02", "2020-12-31")
    print(f"\nAblauf 2020 (leer ab 2020-01-02): {len(e.auftraege)} Aufträge")
    for d, s, art, z, ist, k in e.auftraege[:16]:
        print(f"  {d.date()} {KURZ[s]} {art:7s} auf {_p(z):>7s} (Ist {_p(ist)}, {k})")

    print("\n| Lauf | Zeitraum | Ø Monat | Ø Monat (Kal.) | Jahresrendite | Rücksetzer | Calmar |"
          " Käufe | Verkäufe | Aufträge |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for von, bis in [("2013-01-02", "2020-12-30"), ("2021-01-04", "2026-12-23")]:
        for name, f, sw in [("D", 1.0, SCHWELLE), ("D halb", 0.5, SCHWELLE / 2)]:
            e = simuliere(m, soll, von, bis, schwelle=sw, faktor=f)
            k = kennzahlen(e.kurve)
            print(f"| {name} | {k['von']}–{k['bis']} | {_p(k['monat_tage'], 3)} | "
                  f"{_p(k['monat_kal'], 3)} | {_p(k['cagr'])} | {_p(k['dd'], 2)} | "
                  f"{k['calmar']:.2f} | {e.kaeufe} | {e.verkaeufe} | {len(e.auftraege)} |")
        k = kennzahlen(halten(m, von, bis))
        print(f"| SXRV halten | {k['von']}–{k['bis']} | {_p(k['monat_tage'], 3)} | "
              f"{_p(k['monat_kal'], 3)} | {_p(k['cagr'])} | {_p(k['dd'], 2)} | "
              f"{k['calmar']:.2f} | 1 | 0 | 1 |")

    d = pd.Timestamp("2026-12-23")
    print(f"\nSoll 2026-12-23: {soll_text(soll.loc[d])}")
    s_neu = sig.loc["2026-12-24", "soll"]
    print(f"Nach US-Schluss 2026-12-24: Soll A {_p(s_neu)}, SXRV-Anteil daraus "
          f"{_p(ANTEIL_A * s_neu)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
