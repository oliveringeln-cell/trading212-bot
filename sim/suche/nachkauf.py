"""Familie „Nachkauf mit Safe Zone“ (Vorschlag Oliver 2026-12-30). Regeln vorab fest, Anmeldung in
gemeinsam/wissen/suchprotokoll.csv (2026-12-30). Eigenes Modul, weil die Regel Hoch, Tief und Eröffnung braucht
(Kerzenmuster, Stop im Tag); die Reihen der Suche haben nur Schluss und Handelskurs.

  python -m sim.suche.nachkauf            Lernen, Prüfen, Kostenwege, Wechselkurs-Timing (nur Kurse bis 2020)

Daten: Kerzen-Archiv (KERZEN_DB), Tageskerzen. Hart abgeschnitten vor dem Siegel (2021-01-01).
  SPY ab 1996, QQQ ab 2000 (vorher zu viele unechte Eröffnungen), Lernen bis 2012, Prüfen 2013-2020.
  Dividenden: Yahoo-Kurse ohne Ausschüttung, deshalb fester Satz auf gehaltene Stücke (SPY 1,8 %, QQQ 0,6 % im Jahr,
  Schätzung), für Strategie und Halten gleich. EUR-ETFs SXR8.DE, SXRV.DE (thesaurierend) nur Prüfen ab 2015.

Regel (wie angemeldet):
  Seitwärts: ADX14 (Wilder) < 20 am Signaltag.
  Kerzen-Go am Signaltag: Hammer (Körper <= 1/3 der Spanne, unterer Docht >= 2x Körper, Schluss im oberen Drittel)
    oder bullisches Engulfing (Vortag rot, heute grün, Eröffnung <= Vortagesschluss, Schluss >= Vortageseröffnung).
  Kauf 1: Seitwärts und Go -> nächste Eröffnung, 1/3 des Kontos.
  Nachkauf k = 1, 2: Schluss <= Kauf1 x (1 - k x d) und Go -> nächste Eröffnung, je 1/3 (Betrag wie Kauf 1).
  Stop vor der Safe Zone: Ø x (1 - s). Tief <= Stop -> Verkauf zum Stop, Eröffnung darunter -> zur Eröffnung.
  Safe Zone ab Schluss >= Ø x 1,01: Boden Ø x 1,01, Stop = max(Boden, Höchstschluss x 0,985). Liegt dieser Stop über
    dem Boden (Gewinnerzone): Stop = max(Boden, Höchstschluss x 0,97). Kein Nachkauf mehr. Stop gilt ab dem Folgetag.
  Ein Trade zur Zeit je Markt, kein neuer Kauf am Verkaufstag.
Kein Broker, keine Orders, keine .env.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

from sim.suche import rechner

SIEGEL_AB = pd.Timestamp("2021-01-01")
LERNEN = {"SPY": ("1996-01-01", "2012-12-31"), "QQQ": ("2000-01-01", "2012-12-31")}
PRUEFEN = ("2013-01-01", "2020-12-31")
EUR_ETF = {"SXR8.DE": "SPY", "SXRV.DE": "QQQ"}
EUR_AB = "2015-01-01"
DIV = {"SPY": 0.018, "QQQ": 0.006, "SXR8.DE": 0.0, "SXRV.DE": 0.0}
VARIANTEN = [(d, s) for d in (0.02, 0.03, 0.04) for s in (0.06, 0.08, 0.10)]
MITTE = (0.03, 0.08)
A_CALMAR_PRUEFEN = 0.88          # Kandidat A 2013-2020 (suchprotokoll.csv, Zeile Trendfonds)
SAFE, ENG, WEIT = 0.01, 0.015, 0.03


@dataclass
class Regel:
    d: float = 0.03
    s: float = 0.08
    nachkauf: bool = True
    einsatz1: float = 1 / 3       # Anteil des Kontos beim ersten Kauf
    vorwissen: bool = False       # Probe: Go nur, wenn der Schluss in 5 Tagen >= 1 % höher liegt


# ---------------------------------------------------------------------------
def laden() -> dict[str, pd.DataFrame]:
    from sim.kerzen import archiv
    d = archiv.lesen(["SPY", "QQQ", "SXR8.DE", "SXRV.DE", "EURUSD=X"], "1d", bis=str(SIEGEL_AB.date()))
    for k, g in d.items():
        assert g.index.max() < SIEGEL_AB, k
    return d


def adx(h, l, c, n: int = 14) -> np.ndarray:
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    up, dn = h[1:] - h[:-1], l[:-1] - l[1:]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    ndm = np.where((dn > up) & (dn > 0), dn, 0.0)

    def wilder(x):
        out = np.full(len(x), np.nan)
        if len(x) < n:
            return out
        out[n - 1] = x[:n].sum()
        for i in range(n, len(x)):
            out[i] = out[i - 1] - out[i - 1] / n + x[i]
        return out
    atr, p, m = wilder(tr), wilder(pdm), wilder(ndm)
    with np.errstate(invalid="ignore", divide="ignore"):
        pdi, ndi = 100 * p / atr, 100 * m / atr
        dx = 100 * abs(pdi - ndi) / (pdi + ndi)
    a = np.full(len(dx), np.nan)
    ok = np.flatnonzero(~np.isnan(dx))
    if len(ok) >= n:
        i0 = ok[0] + n - 1
        a[i0] = np.nanmean(dx[ok[0]:i0 + 1])
        for i in range(i0 + 1, len(dx)):
            a[i] = (a[i - 1] * (n - 1) + dx[i]) / n
    return np.concatenate([[np.nan], a])


def kerzen_go(o, h, l, c) -> np.ndarray:
    sp = h - l
    kor = abs(c - o)
    unten = np.minimum(o, c) - l
    with np.errstate(invalid="ignore", divide="ignore"):
        hammer = (sp > 0) & (kor <= sp / 3) & (unten >= 2 * kor) & (c >= l + 2 * sp / 3)
    po, pc = np.r_[np.nan, o[:-1]], np.r_[np.nan, c[:-1]]
    engulf = (pc < po) & (c > o) & (o <= pc) & (c >= po)
    return hammer | engulf


def handeln(df: pd.DataFrame, von: str, bis: str, regel: Regel, kosten_pct: float, div: float,
            fx: pd.Series | None = None) -> dict:
    """Ein Markt, ein Konto. fx = USD je EUR (Konto in EUR, Anlage in USD), None = Konto in Anlagewährung."""
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    seit = adx(h, l, c) < 20
    go = kerzen_go(o, h, l, c)
    if regel.vorwissen:
        zuk = np.r_[c[5:], np.full(5, np.nan)]
        go = zuk >= c * 1.01
    idx = df.index
    i0, i1 = idx.searchsorted(pd.Timestamp(von)), idx.searchsorted(pd.Timestamp(bis), side="right")
    w = np.ones(len(df)) if fx is None else (1 / fx.reindex(idx).ffill().bfill().to_numpy(float))   # EUR je USD
    hk, dtag = kosten_pct / 100 / 2, (1 + div) ** (1 / 252)
    cash, stk = 1.0, 0.0
    eq, trades = [], []
    t = None            # offener Trade
    auftrag = None      # ('kauf', betrag) zur nächsten Eröffnung
    for i in range(i0, i1):
        verkauft = False
        if auftrag is not None:                                  # Kauf zur Eröffnung
            betrag = min(auftrag, cash)
            n = betrag / (1 + hk) / (o[i] * w[i])
            stk += n; cash -= betrag
            if t is None:
                t = dict(ein=idx[i], kauf1=o[i], kosten=0.0, nk=0, safe=False, weit=False, hoch=c[i], stop=None,
                         einsatz=betrag, stk=0.0, wert_ein=0.0)
            else:
                t["nk"] += 1
            t["stk"] += n; t["wert_ein"] += n * o[i]; t["einsatz_ges"] = t.get("einsatz_ges", 0) + betrag
            t["avg"] = t["wert_ein"] / t["stk"]
            if not t["safe"]:
                t["stop"] = t["avg"] * (1 - regel.s)
            auftrag = None
        if t is not None and t["stop"] is not None and i > idx.get_loc(t["ein"]) - 0 and l[i] <= t["stop"] \
                and not (t.get("stop_ab") is not None and i < t["stop_ab"]):
            px = min(o[i], t["stop"])                              # Kurslücke darunter: zur Eröffnung
            erloes = stk * px * w[i] * (1 - hk)
            cash += erloes
            trades.append(dict(ein=str(t["ein"].date()), aus=str(idx[i].date()), nk=t["nk"], safe=t["safe"],
                               r=erloes / t["einsatz_ges"] - 1, tage=int((idx[i] - t["ein"]).days),
                               einsatz=t["einsatz_ges"]))
            stk, t, verkauft = 0.0, None, True
        if stk:
            stk *= dtag
        wert = cash + stk * c[i] * w[i] * (1 - hk)
        eq.append(wert)
        # Entscheidungen zum Schluss (gelten ab morgen)
        if t is not None:
            t["hoch"] = max(t["hoch"], c[i])
            if not t["safe"] and c[i] >= t["avg"] * (1 + SAFE):
                t["safe"] = True
            if t["safe"]:
                boden = t["avg"] * (1 + SAFE)
                eng = max(boden, t["hoch"] * (1 - ENG))
                if eng > boden:
                    t["weit"] = True
                neu = max(boden, t["hoch"] * (1 - WEIT)) if t["weit"] else eng
                t["stop"] = neu
                t["stop_ab"] = i + 1
            elif regel.nachkauf and t["nk"] < 2 and go[i] and c[i] <= t["kauf1"] * (1 - (t["nk"] + 1) * regel.d):
                auftrag = t["einsatz"]
        elif not verkauft and i + 1 < i1 and seit[i] and go[i]:
            auftrag = wert * regel.einsatz1
    if t is not None:                                            # offen am Ende: zum Schluss bewertet
        trades.append(dict(ein=str(t["ein"].date()), aus="offen", nk=t["nk"], safe=t["safe"],
                           r=(stk * c[i1 - 1] * w[i1 - 1] * (1 - hk)) / t["einsatz_ges"] - 1,
                           tage=int((idx[i1 - 1] - t["ein"]).days), einsatz=t["einsatz_ges"]))
    eq = np.array(eq)
    tage = ((idx[i0:i1] - pd.Timestamp("1970-01-01")).days).to_numpy()
    k = rechner.kennzahlen(eq / 1.0, tage)
    r = np.array([x["r"] for x in trades])
    k.update(trades=len(trades), treffer=float((r > 0).mean()) if len(r) else None,
             pf=float(r[r > 0].sum() / -r[r < 0].sum()) if (r < 0).any() else None,
             avg_r=float(r.mean()) if len(r) else None, schlechtester=float(r.min()) if len(r) else None,
             mit_nachkauf=int(sum(x["nk"] > 0 for x in trades)), safe_zone=int(sum(x["safe"] for x in trades)),
             haltetage=float(np.mean([x["tage"] for x in trades])) if trades else None,
             liste=trades, kurve=eq)
    return k


def halten(df, von, bis, kosten_pct, div, fx=None) -> dict:
    idx = df.index
    i0, i1 = idx.searchsorted(pd.Timestamp(von)), idx.searchsorted(pd.Timestamp(bis), side="right")
    w = np.ones(len(df)) if fx is None else (1 / fx.reindex(idx).ffill().bfill().to_numpy(float))
    hk = kosten_pct / 100 / 2
    o, c = df["open"].to_numpy(float), df["close"].to_numpy(float)
    stk = 1 / (1 + hk) / (o[i0] * w[i0])
    n = np.arange(i1 - i0)
    eq = stk * (1 + div) ** (n / 252) * c[i0:i1] * w[i0:i1] * (1 - hk)
    tage = ((idx[i0:i1] - pd.Timestamp("1970-01-01")).days).to_numpy()
    k = rechner.kennzahlen(eq, tage)
    k["kurve"] = eq
    return k


def gates(k: dict, h: dict, doppelt: dict, nachbarn: list[dict]) -> dict:
    cal, hc = k["calmar"] or -9, h["calmar"] or -9
    g = dict(calmar_ok=cal > hc, dd_ok=k["dd"] >= -20, jahre_ok=k["jahre_plus"] >= 0.6,
             nachbarn_ok=all((n["calmar"] or -9) >= 0.7 * cal for n in nachbarn) if cal > 0 else False,
             doppelt_ok=(doppelt["calmar"] or -9) > hc, trades_ok=k["trades"] >= 30)
    g = {k: bool(v) for k, v in g.items()}
    g["bestanden"] = all(g.values())
    return g


def fx_timing(fx: pd.Series, schwelle: float = 0.0025) -> dict:
    """Tausch EUR->USD sofort gegen Warten auf einen Tag mit EUR/USD >= +0,25 % zum Vortag (bis 2020)."""
    x = fx[(fx.index >= "2004-01-01") & (fx.index <= "2020-12-31")].dropna()
    v = x.to_numpy()
    sprung = np.r_[False, v[1:] / v[:-1] - 1 >= schwelle]
    naechst = np.full(len(v), -1)
    j = -1
    for i in range(len(v) - 1, -1, -1):
        naechst[i] = j
        if sprung[i]:
            j = i
    ok = naechst >= 0
    gew = v[naechst[ok]] / v[ok] - 1
    warten = (naechst[ok] - np.flatnonzero(ok))
    return dict(tage=int(ok.sum()), gewinn_mittel_pct=100 * float(gew.mean()), gewinn_median_pct=100 * float(np.median(gew)),
                besser_anteil=float((gew > 0).mean()), schlechter_als_015_anteil=float((gew < -0.0015).mean()),
                warten_mittel=float(warten.mean()), warten_max=int(warten.max()), sprungtage_je_jahr=float(sprung.sum() / 17))


def run() -> dict:
    D = laden()
    for s in D:
        D[s].attrs["sym"] = s
    fx = D["EURUSD=X"]["close"]
    res = dict(lernen=[], pruefen=[], eur_etf=[], vergleiche=[], probe=[], kostenwege=[], fx=fx_timing(fx))
    # Lernen (USD, ohne Wechselkurs), alle Varianten, 0,5 % und 0,1 %
    for sym, (v, b) in LERNEN.items():
        for kosten in (0.5, 0.1):
            hl = halten(D[sym], v, b, kosten, DIV[sym])
            for d, s in VARIANTEN:
                k = handeln(D[sym], v, b, Regel(d, s), kosten, DIV[sym])
                res["lernen"].append(_z(sym, kosten, f"d {d:.0%} s {s:.0%}", k, hl))
    # Probe mit Vorwissen (Mitte, Lernen und Prüfen, 0,5 %)
    for sym in LERNEN:
        for v, b, zr in ((*LERNEN[sym], "Lernen"), (*PRUEFEN, "Prüfen")):
            fxa = fx if zr == "Prüfen" else None
            hl = halten(D[sym], v, b, 0.5, DIV[sym], fxa)
            k = handeln(D[sym], v, b, Regel(*MITTE, vorwissen=True), 0.5, DIV[sym], fxa)
            dop = handeln(D[sym], v, b, Regel(*MITTE, vorwissen=True), 1.0, DIV[sym], fxa)
            nb = [handeln(D[sym], v, b, Regel(*n, vorwissen=True), 0.5, DIV[sym], fxa) for n in _nachbarn()]
            z = _z(sym, 0.5, f"Vorwissen {zr}", k, hl); z["gates"] = gates(k, hl, dop, nb)
            res["probe"].append(z)
    # Prüfen: EUR-Konto, US-ETF, 0,5 % (heute), alle Varianten; Gates für die Mitte
    for sym in LERNEN:
        v, b = PRUEFEN
        hl = halten(D[sym], v, b, 0.5, DIV[sym], fx)
        ks = {}
        for d, s in VARIANTEN:
            ks[(d, s)] = handeln(D[sym], v, b, Regel(d, s), 0.5, DIV[sym], fx)
            res["pruefen"].append(_z(sym, 0.5, f"d {d:.0%} s {s:.0%}", ks[(d, s)], hl))
        dop = handeln(D[sym], v, b, Regel(*MITTE), 1.0, DIV[sym], fx)
        g = gates(ks[MITTE], hl, dop, [ks[n] for n in _nachbarn()])
        res["pruefen"].append(dict(markt=sym, art="Gates Mitte d 3 % s 8 %", gates=g,
                                   besser_als_A=bool((ks[MITTE]["calmar"] or -9) > A_CALMAR_PRUEFEN)))
        for name, rg in (("ohne Nachkauf (1/3)", Regel(*MITTE, nachkauf=False)),
                         ("ohne Nachkauf, voller Einsatz", Regel(*MITTE, nachkauf=False, einsatz1=1.0))):
            res["vergleiche"].append(_z(sym, 0.5, name, handeln(D[sym], v, b, rg, 0.5, DIV[sym], fx), hl))
        # Kostenwege für die Mitte
        res["kostenwege"].append(_z(sym, 0.5, "EUR-Konto, US-ETF (heute)", ks[MITTE], hl))
        res["kostenwege"].append(_z(sym, 0.2, "USD-Konto (einmal Tausch)", _usd(D[sym], v, b, Regel(*MITTE), fx),
                                    _usd(D[sym], v, b, None, fx, halten_statt=True)))
    # EUR-ETF ab 2015, 0,1 %
    for e, us in EUR_ETF.items():
        hl = halten(D[e], EUR_AB, PRUEFEN[1], 0.1, 0.0)
        k = handeln(D[e], EUR_AB, PRUEFEN[1], Regel(*MITTE), 0.1, 0.0)
        res["kostenwege"].append(_z(e, 0.1, "EUR-ETF ab 2015", k, hl))
        k2 = handeln(D[us], EUR_AB, PRUEFEN[1], Regel(*MITTE), 0.5, DIV[us], fx)
        res["kostenwege"].append(_z(us, 0.5, "EUR-Konto, US-ETF ab 2015 (Vergleich)", k2,
                                    halten(D[us], EUR_AB, PRUEFEN[1], 0.5, DIV[us], fx)))
    return res


def _nachbarn():
    d, s = MITTE
    return [(round(d - 0.01, 4), s), (round(d + 0.01, 4), s), (d, round(s - 0.02, 4)), (d, round(s + 0.02, 4))]


def _usd(df, v, b, regel, fx, halten_statt: bool = False):
    """Kostenweg USD-Konto: Geld einmal tauschen (0,15 % hin, 0,15 % zurück), je Rundreise nur 0,2 %, Ergebnis in EUR.
    Das ganze Konto liegt in USD, also wirkt der Wechselkurs auch auf das freie Geld."""
    sym = df.attrs["sym"]
    k = halten(df, v, b, 0.2, DIV[sym]) if halten_statt else handeln(df, v, b, regel, 0.2, DIV[sym])
    idx = df.index
    i0, i1 = idx.searchsorted(pd.Timestamp(v)), idx.searchsorted(pd.Timestamp(b), side="right")
    wf = (1 / fx.reindex(idx).ffill().bfill().to_numpy(float))[i0:i1]
    eur = k["kurve"] * (1 - 0.0015) * wf / wf[0] * (1 - 0.0015)
    out = rechner.kennzahlen(eur, ((idx[i0:i1] - pd.Timestamp("1970-01-01")).days).to_numpy())
    out.update({x: k.get(x) for x in ("trades", "treffer", "pf", "avg_r", "schlechtester", "mit_nachkauf", "safe_zone", "haltetage")})
    return out


def _z(markt, kosten, name, k, h) -> dict:
    return dict(markt=markt, kosten=kosten, name=name, monat=k["monat"], dd=k["dd"], calmar=k["calmar"],
                jahre_plus=k["jahre_plus"], trades=k.get("trades"), treffer=k.get("treffer"), pf=k.get("pf"),
                avg_r=k.get("avg_r"), schlechtester=k.get("schlechtester"), mit_nachkauf=k.get("mit_nachkauf"),
                safe_zone=k.get("safe_zone"), haltetage=k.get("haltetage"),
                halten_monat=h["monat"], halten_dd=h["dd"], halten_calmar=h["calmar"])


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(run(), indent=1, ensure_ascii=False, default=lambda o: None))
