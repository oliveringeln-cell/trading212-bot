"""Index-Hypothesen H1 und H2 (Gameplan 2026-12-18, Aufgaben 4 und 5). Regeln VORAB festgelegt, einmal gerechnet,
nicht nachjustiert. Daten: Yahoo-Tageskerzen ^GSPC (S&P 500) und ^NDX (Nasdaq-100) ab 2010 (Kursindex ohne
Dividenden; Strategie und Halten gleich behandelt. Bargeld bringt 0 % Zins, das ist vorsichtig fuer die Strategien).

Zeitraeume: Training 2012-01-01 bis 2020-12-31, ungesehen 2021-01-01 bis Datenende. Jeder Zeitraum startet flach
mit eigenem Konto. Kosten je Rundreise c (je Richtung c/2): 0,1 % (Annahme EUR-UCITS-ETF ohne FX, ungeprueft,
Dilara prueft in der App) und 0,5 % (heutiger Stand mit USD-Aktien) zum Vergleich.

H1 „Index-Trend in Dritteln“ (Grok, Video uJOXkz3qgw8):
  Drei unabhaengige Drittel. Drittel k ist investiert, solange der Schluss STRIKT ueber SMA50 / SMA150 / SMA200
  liegt (Schluss des Tages inklusive). Entscheidung zum Schluss, Ausfuehrung zur naechsten Eroeffnung.
  H1 = nur das wechselnde Drittel handeln. Vergleich (zaehlt nicht als eigene Variante): Original = bei jedem
  Stufenwechsel ganze Position schliessen und mit neuer Stufe neu kaufen.
  Ein Trade = ein Drittel rein und wieder raus (Ertrag in % des Drittels, nach Kosten).

H2 „Dip-Kauf am Index“ (Gemini, gleiche Quelle), ohne Hebel, 100 % investiert, eine Position:
  IBS = (Schluss - Tief) / (Hoch - Tief). IBS < 0,20 -> Kauf. Stop = Schluss des Signaltags - 2,5 x ATR20
  (ATR = Mittel der True Range ueber 20 Tage). Ausstieg: ein Tag schliesst mit IBS > 0,5, oder nach 2 Tagen
  (Einstiegstag zaehlt als 1) -> Ausstiegssignal zum Schluss. Stop intraday: Tief <= Stop -> Verkauf zum Stop,
  bei Kursluecke darunter zur Eroeffnung. Kein neuer Einstieg am Ausstiegstag.
  Zwei Fuellarten, beide ausgewiesen:
    (a) „Schluss“: Kauf und Verkauf zum Schlusskurs des Signaltags (Obergrenze; real nur mit Order kurz vor
        Schluss). Einstiegstag = Signaltag.
    (b) „Eroeffnung“: Kauf und Verkauf zur naechsten Eroeffnung (unser heutiges Modell). Einstiegstag = Tag nach
        dem Signal.
  Kosten-Schwelle: Kosten je Rundreise, ab denen PF unter 1,0 und 1,3 faellt (aus den Brutto-Trades exakt).

Gates (aus wissen/strategie.md, angepasst, weil es keinen Stop/kein R gibt): PF >= 1,3, >= 100 Trades,
Max-DD <= 25 %, >= 60 % der Kalenderjahre 2012-heute positiv, Hold-out = ungesehener Zeitraum positiv mit
Ø Trade >= 50 % des Ø Trades im Training. Halten des Index wird daneben gestellt (kein Gate).
Achtung Leitungsfrage: Beide Regeln setzen 33-100 % des Kontos ohne Stop bzw. mit weitem Stop ein. Die
0,75-%-Risiko-Regel gilt hier nicht; das muss ein Mensch entscheiden, bevor so etwas live geht.
Nachtrag 2026-12-19, vorab fest (Research-Tag `wissen/research-videos-2026-12-18.md`, Raenge 1 und 2), gleiche
Kosten, gleicher Datensplit, gleiche Gates:
H3 „Turn-of-the-Month“, nur S&P 500: Kauf zum Schluss am 5.-letzten Handelstag des Monats, Verkauf zum Schluss
  am 3. Handelstag des Folgemonats, sonst Bargeld. 100 % investiert. Handelstage = Tage mit Indexkerze. Nur Monate,
  deren Folgemonat schon 3 Handelstage in den Daten hat; Trade zaehlt zu dem Zeitraum, in dem er ganz liegt.
H1b „SMA200 mit +-4-%-Band“ (Variante der H1-Familie), beide Indizes: Zustand „investiert“ beginnt, wenn der
  Schluss > 1,04 x SMA200, und endet, wenn der Schluss < 0,96 x SMA200 (dazwischen bleibt der alte Zustand).
  Entscheidung zum Schluss, Ausfuehrung zur naechsten Eroeffnung, 100 % investiert. Offene Position am Ende eines
  Zeitraums wird zum letzten Schluss bewertet und als Trade gezaehlt („datenende“).
Kein Broker, keine Orders, nur Rechnen.
"""
from __future__ import annotations

import json
import pickle
from datetime import date, datetime

import numpy as np
import pandas as pd

from sim import marketdata as md
from sim.lab import daten as dl
from sim.metrics import GATE_DD, GATE_PF, GATE_TRADES, GATE_WF_SHARE, fmt, pf

INDIZES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq-100"}
TRAINING = ("2012-01-01", "2020-12-31")
UNGESEHEN = ("2021-01-01", "2099-12-31")
KOSTEN = (0.1, 0.5)
CACHE = dl.ROOT / "data" / "lab" / "index_1d.pkl"


# ---------------------------------------------------------------------------
def laden(neu: bool = False, bis: date | None = None) -> dict[str, pd.DataFrame]:
    """Index-Tageskerzen, moeglichst aus dem Zwischenspeicher.

    `bis` ist der Tag, der mindestens dabei sein muss (Standard: letzter fertiger US-Handelstag). Ist der Speicher aelter,
    wird neu geladen. Reicht auch das nicht: Fehler, wenn `bis` verlangt war, sonst eine Warnung. Nie still mit alten Kursen."""
    muss = bis or md.last_final_day()
    alt = pickle.loads(CACHE.read_bytes()) if CACHE.exists() and not neu else None
    if alt is not None and not _zu_alt(alt, muss):
        return alt
    out = _abrufen()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps(out))
    fehlt = _zu_alt(out, muss)
    if fehlt and bis is not None:
        raise RuntimeError(f"Index-Kurse reichen nicht bis {muss}: {fehlt}")
    if fehlt:
        print(f"WARNUNG: Index-Kurse reichen nicht bis {muss}: {fehlt}")
    return out


def _zu_alt(daten: dict[str, pd.DataFrame], bis: date) -> str:
    """Leerer Text, wenn alle Reihen bis `bis` reichen."""
    return ", ".join(f"{INDIZES.get(s, s)} endet am {d.index[-1].date()}" for s, d in daten.items() if d.index[-1].date() < bis)


def _abrufen() -> dict[str, pd.DataFrame]:
    import yfinance as yf
    out, fertig = {}, pd.Timestamp(md.last_final_day())
    for s in INDIZES:
        d = yf.download(s, start="2010-01-01", interval="1d", auto_adjust=False, progress=False)
        if isinstance(d.columns, pd.MultiIndex):
            d.columns = d.columns.get_level_values(0)
        d = d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna(subset=["open", "close"])
        d.index = pd.to_datetime(d.index).tz_localize(None)
        out[s] = d[d.index.normalize() <= fertig]                          # laufende (unfertige) Kerze weg
    return out


def _netto(g: float, c_pct: float) -> float:
    h = c_pct / 100 / 2
    return (1 + g) * (1 - h) / (1 + h) - 1


# ---------------------------------------------------------------------------
# H1
def h1_verlauf(d: pd.DataFrame, von: str, bis: str, c_pct: float) -> tuple[pd.Series, list[float], list[float], float]:
    """H1 Tag fuer Tag. Rueckgabe: Kontokurve (Start 1,0), Ergebnis je verkauftem Drittel, Ergebnis je noch offenem Drittel
    (zum letzten Schluss bewertet), Investitionsgrad."""
    c = d["close"]
    stufen = pd.concat([(c > c.rolling(n).mean()).astype(float) for n in (50, 150, 200)], axis=1)
    stufen.columns = [50, 150, 200]
    x = d[(d.index >= von) & (d.index <= bis)]
    st = stufen.shift(1).fillna(0).loc[x.index]      # Entscheidung gestern zum Schluss, heute zur Eroeffnung
    h = c_pct / 100 / 2
    cash, units = 1.0, np.zeros(3)          # je Drittel Stueck; Kapital gemeinsam
    soll_alt = np.zeros(3)
    eq, trades, offen = [], [], [None, None, None]
    o, cl = x["open"].values, x["close"].values
    for j in range(len(x)):
        soll = st.iloc[j].values
        if (soll != soll_alt).any():
            px = o[j]
            wert = cash + units.sum() * px
            for k in range(3):
                if soll_alt[k] and not soll[k]:          # Drittel raus
                    cash += units[k] * px * (1 - h)
                    trades.append(_netto(px / offen[k] - 1, c_pct))
                    units[k], offen[k] = 0.0, None
            for k in range(3):
                if soll[k] and not soll_alt[k]:          # Drittel rein: ein Drittel des aktuellen Kontowerts
                    betrag = min(wert / 3, cash / (1 + h))
                    units[k] = betrag / px
                    cash -= betrag * (1 + h)
                    offen[k] = px
            soll_alt = soll.copy()
        eq.append(cash + units.sum() * cl[j] * (1 - h))
    noch_offen = [_netto(cl[-1] / e - 1, c_pct) for e in offen if e is not None]
    return pd.Series(eq, index=x.index), trades, noch_offen, float(st.mean(axis=1).mean())


def h1(d: pd.DataFrame, von: str, bis: str, c_pct: float) -> dict:
    eq, trades, _, investiert = h1_verlauf(d, von, bis, c_pct)
    return _auswertung(eq, trades, exposure=investiert)


def _h1_original(d: pd.DataFrame, von: str, bis: str, c_pct: float) -> dict:
    """Original: bei jedem Stufenwechsel alles verkaufen und mit neuer Stufe neu kaufen."""
    c = d["close"]
    n_st = sum((c > c.rolling(n).mean()).astype(int) for n in (50, 150, 200))
    x = d[(d.index >= von) & (d.index <= bis)]
    n_st = n_st.shift(1).fillna(0).loc[x.index]      # Entscheidung gestern zum Schluss
    h = c_pct / 100 / 2
    cash, units, alt, einstieg = 1.0, 0.0, 0, None
    eq, trades = [], []
    o, cl = x["open"].values, x["close"].values
    for j in range(len(x)):
        soll = int(n_st.iloc[j])
        if soll != alt:
            px = o[j]
            if units:
                cash += units * px * (1 - h)
                trades.append(_netto(px / einstieg - 1, c_pct))
                units, einstieg = 0.0, None
            if soll:
                betrag = cash * soll / 3 / (1 + h)
                units = betrag / px
                cash -= betrag * (1 + h)
                einstieg = px
            alt = soll
        eq.append(cash + units * cl[j] * (1 - h))
    return _auswertung(pd.Series(eq, index=x.index), trades, exposure=float(n_st.mean() / 3))


# ---------------------------------------------------------------------------
# H2
def h2_brutto(d: pd.DataFrame, von: str, bis: str, fuellung: str) -> tuple[list[dict], pd.DataFrame]:
    """Trades vor Kosten (Ein- und Ausstiegskurs, Tage). fuellung: 'schluss' oder 'eroeffnung'."""
    rng = d["high"] - d["low"]
    ibs = ((d["close"] - d["low"]) / rng).where(rng > 0)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - d["close"].shift()).abs(),
                    (d["low"] - d["close"].shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(20).mean()
    x = d[(d.index >= von) & (d.index <= bis)]
    I, A = ibs.loc[x.index].values, atr.loc[x.index].values
    o, hi, lo, cl = x["open"].values, x["high"].values, x["low"].values, x["close"].values
    n = len(x)
    trades = []
    j = 0
    while j < n:
        if not (I[j] == I[j]) or not (A[j] == A[j]) or I[j] >= 0.20:
            j += 1
            continue
        stop = cl[j] - 2.5 * A[j]
        if fuellung == "schluss":
            e_j, e_px, tag1 = j, cl[j], j
        else:
            if j + 1 >= n:
                break
            e_j, e_px, tag1 = j + 1, o[j + 1], j + 1
            if o[j + 1] <= stop:            # Eroeffnung schon unter dem Stop: Kauf faellt aus
                j += 1
                continue
        # Halten: ab Einstiegstag; Stop gilt an jedem Tag nach dem Einstieg (bei Fuellart b auch am Einstiegstag)
        k = tag1
        a_px, a_j, grund = None, None, None
        while k < n:
            if (k > e_j or fuellung == "eroeffnung") and lo[k] <= stop:
                a_px, a_j, grund = (o[k] if k > e_j and o[k] <= stop else stop), k, "stop"
                break
            tag_nr = k - tag1 + 1
            if (I[k] == I[k] and I[k] > 0.5) or tag_nr >= 2:
                grund = "ibs" if (I[k] == I[k] and I[k] > 0.5) else "zeit"
                if fuellung == "schluss":
                    a_px, a_j = cl[k], k
                else:
                    if k + 1 >= n:
                        a_px, a_j, grund = cl[k], k, "datenende"
                    else:
                        a_px, a_j = o[k + 1], k + 1
                break
            k += 1
        if a_px is None:
            a_px, a_j, grund = cl[n - 1], n - 1, "datenende"
        trades.append(dict(ein=str(x.index[e_j].date()), aus=str(x.index[a_j].date()), ein_px=float(e_px),
                           aus_px=float(a_px), brutto=float(a_px / e_px - 1), grund=grund))
        # (a): kein neuer Kauf am Ausstiegstag; (b): Verkauf zur Eroeffnung, Signal am selben Schluss erlaubt
        j = a_j + 1 if fuellung == "schluss" else max(a_j, j + 1)
    return trades, x


def h2(d: pd.DataFrame, von: str, bis: str, c_pct: float, fuellung: str) -> dict:
    trades, x = h2_brutto(d, von, bis, fuellung)
    return aus_trades(x, trades, c_pct)


def aus_trades(x: pd.DataFrame, trades: list[dict], c_pct: float) -> dict:
    """Konto aus einer Trade-Liste (ein/aus = Datum, ein_px/aus_px, brutto, grund), 100 % investiert."""
    # Kontoverlauf: investiert vom Einstieg bis zum Ausstieg, Bewertung zum Schluss
    cl = x["close"]
    eq = pd.Series(np.nan, index=x.index)
    wert, h = 1.0, c_pct / 100 / 2
    letzt = x.index[0]
    for t in trades:
        ein, aus = pd.Timestamp(t["ein"]), pd.Timestamp(t["aus"])
        eq[(eq.index >= letzt) & (eq.index < ein)] = wert
        stk = wert / (1 + h) / t["ein_px"]
        lauf = (eq.index >= ein) & (eq.index < aus)
        eq[lauf] = stk * cl[lauf] * (1 - h)
        wert = stk * t["aus_px"] * (1 - h)
        eq[eq.index == aus] = wert
        letzt = aus
    eq[eq.index > letzt] = wert
    eq = eq.ffill().fillna(1.0)
    netto = [_netto(t["brutto"], c_pct) for t in trades]
    # Investitionsgrad in gehaltenen Naechten: Kauf- und Verkaufstag zusammen zaehlen als ein Tag, nicht als zwei
    tage_inv = sum(len(x.loc[t["ein"]:t["aus"]]) - 1 for t in trades)
    r = _auswertung(eq, netto, exposure=tage_inv / max(len(x), 1))
    r["brutto_avg_trade_pct"] = round(float(np.mean([t["brutto"] for t in trades]) * 100), 4) if trades else None
    r["gruende"] = pd.Series([t["grund"] for t in trades]).value_counts().to_dict() if trades else {}
    return r


def tom_brutto(d: pd.DataFrame, von: str, bis: str) -> tuple[list[dict], pd.DataFrame]:
    """H3 Turn-of-the-Month: Kauf Schluss 5.-letzter Handelstag, Verkauf Schluss 3. Handelstag des Folgemonats."""
    x = d[(d.index >= von) & (d.index <= bis)]
    monate = [g.index for _, g in d.groupby(d.index.to_period("M"))]
    trades = []
    for m, n in zip(monate[:-1], monate[1:]):
        if len(m) < 5 or len(n) < 3:
            continue
        ein, aus = m[-5], n[2]
        if ein < pd.Timestamp(von) or aus > pd.Timestamp(bis):
            continue
        e, a = float(d.at[ein, "close"]), float(d.at[aus, "close"])
        trades.append(dict(ein=str(ein.date()), aus=str(aus.date()), ein_px=e, aus_px=a, brutto=a / e - 1, grund="tom"))
    return trades, x


def band_brutto(d: pd.DataFrame, von: str, bis: str) -> tuple[list[dict], pd.DataFrame]:
    """H1b SMA200 mit +-4-%-Band, Ausfuehrung zur naechsten Eroeffnung."""
    c = d["close"].values
    sma = d["close"].rolling(200).mean().values
    st, inv = np.zeros(len(d)), False
    for i in range(len(d)):
        if sma[i] == sma[i]:
            if not inv and c[i] > 1.04 * sma[i]:
                inv = True
            elif inv and c[i] < 0.96 * sma[i]:
                inv = False
        st[i] = inv
    ziel = pd.Series(st, index=d.index).shift(1).fillna(0)
    x = d[(d.index >= von) & (d.index <= bis)]
    z = ziel.loc[x.index].values
    o = x["open"].values
    trades, offen = [], None
    for j in range(len(x)):
        if z[j] and offen is None:
            offen = j
        elif not z[j] and offen is not None:
            trades.append(dict(ein=str(x.index[offen].date()), aus=str(x.index[j].date()), ein_px=float(o[offen]),
                               aus_px=float(o[j]), brutto=float(o[j] / o[offen] - 1), grund="band"))
            offen = None
    if offen is not None:
        cl = float(x["close"].iloc[-1])
        trades.append(dict(ein=str(x.index[offen].date()), aus=str(x.index[-1].date()), ein_px=float(o[offen]),
                           aus_px=cl, brutto=cl / float(o[offen]) - 1, grund="datenende"))
    return trades, x


def schwelle_pf(brutto: list[float], ziel: float) -> float | None:
    """Kleinste Kosten je Rundreise (%), ab der der PF unter ziel faellt (aus Brutto-Trades, 0,005 % genau)."""
    def p(c):
        return pf([_netto(g, c) for g in brutto])
    if p(0.0) < ziel:
        return None
    lo, hi = 0.0, 5.0
    if p(hi) >= ziel:
        return float("inf")
    while hi - lo > 0.005:
        m = (lo + hi) / 2
        lo, hi = (m, hi) if p(m) >= ziel else (lo, m)
    return round(hi, 3)


# ---------------------------------------------------------------------------
def _auswertung(eq: pd.Series, trades: list[float], exposure: float) -> dict:
    if eq.empty:
        return dict(trades=0)
    tage = (eq.index[-1] - eq.index[0]).days
    jahre = max(tage / 365.25, 1e-9)
    end = float(eq.iloc[-1] / 1.0)
    cagr = end ** (1 / jahre) - 1 if end > 0 else -1.0
    dd = float((eq / eq.cummax().clip(lower=1.0) - 1).min())
    ye = eq.groupby(eq.index.year).last()
    jahr_r = ye / ye.shift(1).fillna(1.0) - 1
    return dict(trades=len(trades), rendite_pct=round((end - 1) * 100, 2), jahr_pct=round(cagr * 100, 2),
                monat_pct=round(((1 + cagr) ** (1 / 12) - 1) * 100, 3), max_dd_pct=round(dd * 100, 2),
                calmar=round(cagr / -dd, 2) if dd < 0 else None,
                pf=round(pf(trades), 2) if trades else None,
                avg_trade_pct=round(float(np.mean(trades)) * 100, 4) if trades else None,
                treffer_pct=round(float(np.mean([t > 0 for t in trades])) * 100, 1) if trades else None,
                investiert_pct=round(exposure * 100, 1),
                jahre={int(k): round(float(v) * 100, 2) for k, v in jahr_r.items()})


def halten(d: pd.DataFrame, von: str, bis: str, c_pct: float) -> dict:
    x = d[(d.index >= von) & (d.index <= bis)]
    h = c_pct / 100 / 2
    eq = x["close"] / x["open"].iloc[0] / (1 + h) * (1 - h)
    return _auswertung(eq, [], exposure=1.0)


def gates(tr: dict, un: dict, ges: dict) -> dict:
    ges_tr = ges["trades"]
    alle = {**tr.get("jahre", {}), **un.get("jahre", {})}
    wf = float(np.mean([v > 0 for v in alle.values()])) if alle else 0.0
    pf_ges = ges.get("pf")
    g = dict(pf_ok=bool(pf_ges is not None and pf_ges >= GATE_PF), trades_ok=bool(ges_tr >= GATE_TRADES),
             dd_ok=bool(-ges["max_dd_pct"] <= GATE_DD),
             wf_anteil=round(wf, 2), wf_ok=bool(wf >= GATE_WF_SHARE),
             holdout_ok=bool(un["rendite_pct"] > 0 and tr.get("avg_trade_pct") and tr["avg_trade_pct"] > 0
                             and (un.get("avg_trade_pct") or -1) >= 0.5 * tr["avg_trade_pct"]))
    g["bestanden"] = all(g[k] for k in ("pf_ok", "trades_ok", "dd_ok", "wf_ok", "holdout_ok"))
    return g


def gate_text(g: dict) -> str:
    if g["bestanden"]:
        return "**bestanden**"
    return "nein: " + ", ".join(n for k, n in (("pf_ok", "PF"), ("trades_ok", "Trades"), ("dd_ok", "DD"),
                                               ("wf_ok", "Walk-Forward"), ("holdout_ok", "Hold-out")) if not g[k])


def run(neu: bool = False) -> dict:
    data = laden(neu)
    res = dict(erstellt=datetime.now().strftime("%Y-%m-%d %H:%M"), daten={}, zeilen=[], schwellen=[])
    for s, name in INDIZES.items():
        d = data[s]
        res["daten"][name] = f"{d.index[0].date()} bis {d.index[-1].date()}"
        ende = str(d.index[-1].date())
        for c in KOSTEN:
            varianten = [("H1 Drittel", lambda v, b: h1(d, v, b, c)),
                         ("H1 Original (Vergleich)", lambda v, b: _h1_original(d, v, b, c)),
                         ("H2 Dip, Fuellung Schluss (a)", lambda v, b: h2(d, v, b, c, "schluss")),
                         ("H2 Dip, Fuellung Eroeffnung (b)", lambda v, b: h2(d, v, b, c, "eroeffnung")),
                         ("H1b SMA200-Band", lambda v, b: aus_trades(*band_brutto(d, v, b)[::-1], c)),
                         ("Index halten", lambda v, b: halten(d, v, b, c))]
            if s == "^GSPC":
                varianten.insert(-1, ("H3 Turn-of-the-Month", lambda v, b: aus_trades(*tom_brutto(d, v, b)[::-1], c)))
            for vname, f in varianten:
                tr, un = f(*TRAINING), f(*UNGESEHEN)
                ges = f(TRAINING[0], UNGESEHEN[1])
                z = dict(index=name, kosten_pct=c, variante=vname, training=tr, ungesehen=un, gesamt=ges)
                if not vname.startswith("Index"):
                    z["gates"] = gates(tr, un, ges)
                res["zeilen"].append(z)
        quellen = [("H2 (a) Schluss", lambda v, b: h2_brutto(d, v, b, "schluss")[0]),
                   ("H2 (b) Eroeffnung", lambda v, b: h2_brutto(d, v, b, "eroeffnung")[0]),
                   ("H1b SMA200-Band", lambda v, b: band_brutto(d, v, b)[0])]
        if s == "^GSPC":
            quellen.append(("H3 Turn-of-the-Month", lambda v, b: tom_brutto(d, v, b)[0]))
        for lab, fq in quellen:
            for v, b, zr in ((*TRAINING, "Training"), (*UNGESEHEN, "ungesehen"), (TRAINING[0], UNGESEHEN[1], "gesamt")):
                br = [t["brutto"] for t in fq(v, b)]
                res["schwellen"].append(dict(index=name, fuellung=lab, zeitraum=zr, trades=len(br),
                                             brutto_avg_pct=round(float(np.mean(br)) * 100, 4) if br else None,
                                             pf_brutto=round(pf(br), 2) if br else None,
                                             pf10=schwelle_pf(br, 1.0), pf13=schwelle_pf(br, 1.3)))
        res["ende"] = ende
    return res


def bericht(res: dict) -> tuple:
    dl.ROOT.joinpath("data", "lab", "berichte").mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    pj = dl.ROOT / "data" / "lab" / "berichte" / f"index-{stamp}.json"
    pj.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    L = [f"# Index-Hypothesen H1/H2 ({res['erstellt']})", "",
         "Daten: " + ", ".join(f"{k} {v}" for k, v in res["daten"].items()) + ". Training 2012–2020, ungesehen 2021–heute.", "",
         "| Index | Kosten | Variante | Training Ø Monat | Training Max-DD | ungesehen Ø Monat | ungesehen Max-DD | "
         "ungesehen Calmar | Trades ges. | PF ges. | Ø Trade ges. | investiert | Gates |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for z in res["zeilen"]:
        tr, un, ge = z["training"], z["ungesehen"], z["gesamt"]
        L.append(f"| {z['index']} | {fmt(z['kosten_pct'], 1)} % | {z['variante']} | {fmt(tr['monat_pct'], 2)} % | "
                 f"{fmt(tr['max_dd_pct'], 1)} % | {fmt(un['monat_pct'], 2)} % | {fmt(un['max_dd_pct'], 1)} % | "
                 f"{fmt(un['calmar'])} | {ge['trades']} | {fmt(ge.get('pf'))} | "
                 f"{fmt(ge.get('avg_trade_pct'), 3)} % | {fmt(ge['investiert_pct'], 0)} % | "
                 f"{gate_text(z['gates']) if 'gates' in z else '–'} |")
    L += ["", "Kosten-Schwelle (aus Brutto-Trades):", "",
          "| Index | Variante | Zeitraum | Trades | Ø Trade brutto | PF brutto | PF < 1,0 ab | PF < 1,3 ab |",
          "|---|---|---|---|---|---|---|---|"]
    for s in res["schwellen"]:
        f = lambda x: "schon bei 0" if x is None else ("> 5 %" if x == float("inf") else f"{fmt(x, 3)} %")
        L.append(f"| {s['index']} | {s['fuellung']} | {s['zeitraum']} | {s['trades']} | {fmt(s['brutto_avg_pct'], 3)} % | "
                 f"{fmt(s['pf_brutto'])} | {f(s['pf10'])} | {f(s['pf13'])} |")
    pm = pj.with_suffix(".md")
    pm.write_text("\n".join(L) + "\n", encoding="utf-8")
    return pj, pm
