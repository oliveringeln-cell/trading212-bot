"""Suche 5: Kandidat A auf Faktor-Portfolios (Bericht: gemeinsam/wissen/taktik-suche-5.md, Rechenteile: faktor.py).

  python -m sim.suche.runde5 eichen    [--prozesse 4]   findet die Probe einen erfundenen Faktor mit Aufschlag? (nur erfundene Faktoren)
  python -m sim.suche.runde5 rechnen                    die sechs Varianten, Vergleiche, Gates, Kandidat, Pflichtangaben
  python -m sim.suche.runde5 probe     [--prozesse 4]   erfundene Faktoren ohne Aufschlag, 4- und 12-Wochen-Stücke
  python -m sim.suche.runde5 etf                        echte Faktor-ETFs an Xetra bis 2020, nur zur Ansicht
  python -m sim.suche.runde5 text                       Tabellen des Berichts als Markdown
  python -m sim.suche.runde5 alles     [--prozesse 4]   alles nacheinander

Probenwert (für echte und erfundene Faktoren gleich): Vorsprung = Calmar von A auf der Variante minus Calmar von A auf dem Gesamtmarkt über
dieselben Tage, in Lernen und in Prüfen. Eine Variante zählt nur, wenn beide Vorsprünge über null liegen, dann mit ihrem Mittel. Es gilt die beste
der sechs. Getrennt ohne Zins und mit Zins (RF auf beiden Seiten). Bestanden: höchstens 5 % der Faktoren ohne Aufschlag sind mindestens so gut,
bei beiden Stücklängen und beiden Zinsannahmen.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from sim.suche import pruefung, protokoll, quellen, rechner
from sim.suche.bausteine import schwelle
from sim.suche.daten import datum, tag
from sim.suche.faktor import (BIS, HALB, LERNEN_BIS, MARKT, MOM, NACHBARN, NASDAQ, PRUEFEN, QUAL, VARIANTEN, ZINS, A, Erfinder, calmar, erster_tag, gewichte_a,
                              halten, jahre_plus, kennzahl_zeile, konto, lauf, reihen, roh, variante, welt, zinsfaktor)
from sim.suche.zufall import p_wert

FAMILIE = "faktor_auf_a"
IM_PROTOKOLL = "A auf Faktoren"
PROTOKOLL = Path(__file__).resolve().parents[2] / "gemeinsam" / "wissen" / "suchprotokoll.csv"
STUECKE = {"4 Wochen": 20, "12 Wochen": 60}             # Handelstage je Stück
ZUEGE, EICH_ZUEGE, GRENZE, SAAT = 1000, 200, 0.05, 5
STUFEN = (0, 1, 2, 3, 4, 6, 8)                           # Aufschlag in % im Jahr für die Eichung
PERIODEN = ("lernen", "pruefen")
ETFS = {"QDVA.DE": ("USA Momentum", "SXR8.DE"), "QDVB.DE": ("USA Qualität", "SXR8.DE"), "IS3R.DE": ("Welt Momentum", "EUNL.DE"), "IS3Q.DE": ("Welt Qualität", "EUNL.DE"),
        "IWQU.MI": ("Welt Qualität (Mailand, so bei Trading 212)", "EUNL.DE"), "XDEM.DE": ("Welt Momentum", "EUNL.DE"), "XDEQ.DE": ("Welt Qualität", "EUNL.DE")}
KRISEN = pruefung.KRISEN[:-1]                             # ohne 2022 (versiegelt)
STAPEL = 50 if int(np.__version__.split(".")[0]) >= 2 else 1   # altes numpy unter Python 3.14 überschreibt große Tafeln (fallen.md): dort einzeln


def zeiten(w) -> dict:
    return {"lernen": (erster_tag(w), LERNEN_BIS), "pruefen": PRUEFEN, "lang": (erster_tag(w), BIS)}


# ---------------------------------------------------------------------------
# Viele Welten mit gleichem Kalender auf einmal
def tafel(welten: list) -> tuple:
    on = np.stack([w.on[:, 0] for w in welten], 1)
    idt = np.stack([w.idt[:, 0] for w in welten], 1)
    return on, idt


def calmars(welten: list, zf: np.ndarray, von, bis, mit_zins: bool, taktik: dict = A, kosten: float = rechner.KOSTEN, W=None) -> dict:
    """A (oder ein Nachbar) auf jeder Welt: Calmar, größter Rücksetzer, Jahre im Plus, Verkäufe, je Welt."""
    w0 = welten[0]
    on, idt = tafel(welten)
    W = np.stack([gewichte_a(w, taktik)[:, 0] for w in welten], 1) if W is None else W
    E, u, v, s = lauf(on, idt, W, zf, w0.tage, von, bis, schwelle(taktik), kosten, mit_zins)
    t = w0.tage[s]
    e = np.concatenate([np.ones((1, E.shape[1])), E])
    return dict(calmar=calmar(E, t), dd=100 * (e / np.maximum.accumulate(e, axis=0) - 1).min(0), jahre_plus=jahre_plus(E, t), verkaeufe=v, W=W)


class Markt:
    """A auf dem echten Gesamtmarkt und die Vergleiche, die für echte und erfundene Faktoren gleich sind."""

    def __init__(self, R: dict, zeitpunkte: dict):
        self.R = R
        self.w = welt(R[MARKT], R[MARKT], "A auf dem Gesamtmarkt")
        self.zf = zinsfaktor(self.w, R["zins"])
        self.W = gewichte_a(self.w)
        self.c = {}
        for basis, zz in zeitpunkte.items():
            for p, (von, bis) in zz.items():
                for z in ZINS:
                    self.c[(basis, p, z)] = pruefung._calmar(konto(self.w, self.W, self.zf, von, bis, mit_zins=z))
        self.halten_pruefen = pruefung._calmar(halten(self.w, self.zf, *PRUEFEN))


def zeitpunkte(R: dict) -> dict:
    return {b: zeiten(variante(R, b, "selbst")) for b in (MOM, QUAL, HALB)}


def vorspruenge(datensaetze: list, M: Markt, zz: dict) -> np.ndarray:
    """(P, Zins 2, Varianten 6, Perioden 2): Calmar-Vorsprung vor A auf dem Gesamtmarkt. Alle Datensätze haben dieselben Tage."""
    Rs = [reihen(d) for d in datensaetze]
    out = np.zeros((len(Rs), len(ZINS), len(VARIANTEN), len(PERIODEN)))
    for v, (b, s) in enumerate(VARIANTEN):
        welten = [variante(R, b, s) for R in Rs]
        zf = zinsfaktor(welten[0], Rs[0]["zins"])
        W = None
        for zi, z in enumerate(ZINS):
            for pi, p in enumerate(PERIODEN):
                c = calmars(welten, zf, *zz[b][p], z, W=W)
                W = c["W"]
                out[:, zi, v, pi] = c["calmar"] - M.c[(b, p, z)]
    return out


def probenwert(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """x: (..., Varianten, 2 Perioden). Beste Variante: Mittel der zwei Vorsprünge, nur wenn beide über null (sonst -inf)."""
    m = np.where(np.minimum(x[..., 0], x[..., 1]) > 0, x.mean(-1), -np.inf)
    return m.max(-1), m.argmax(-1)


def waehle(x: np.ndarray) -> int | None:
    """Kandidat aus den echten Vorsprüngen (Zins 2, Varianten 6, Perioden 2): vorn in beiden Zeiträumen und mit beiden Zinsannahmen, dann der
    größte Mittelwert ohne Zins. None, wenn keine Variante das schafft."""
    gut = (x.min(axis=(0, 2)) > 0)
    if not gut.any():
        return None
    m = np.where(gut, x[0].mean(-1), -np.inf)
    return int(m.argmax())


# ---------------------------------------------------------------------------
# Gates (2013–2020, ohne Zins), für viele Welten einer Variante auf einmal
def gates(welten: list, R_liste: list, M: Markt) -> dict:
    zf = zinsfaktor(welten[0], R_liste[0]["zins"])
    t = calmars(welten, zf, *PRUEFEN, False)
    t2 = calmars(welten, zf, *PRUEFEN, False, kosten=2 * rechner.KOSTEN, W=t["W"])
    hf = np.array([pruefung._calmar(halten(welt(R[w.rollen[0]], R[w.rollen[0]]), zinsfaktor(w, R["zins"]), *PRUEFEN)) for w, R in zip(welten, R_liste)])
    ziel = np.maximum(hf, M.halten_pruefen)
    nb = np.stack([calmars(welten, zf, *PRUEFEN, False, taktik=n)["calmar"] for n in NACHBARN], 1)
    c = t["calmar"]
    tor = dict(calmar=c > ziel, dd=t["dd"] >= -20, jahre=t["jahre_plus"] >= 0.60, nachbarn=(c > 0) & (nb.min(1) >= 0.70 * c), kosten2=t2["calmar"] > ziel,
               trades=t["verkaeufe"] >= 30)
    return dict(tor=tor, alle=np.all(list(tor.values()), axis=0), wert=dict(calmar=c, dd=t["dd"], jahre_plus=t["jahre_plus"], verkaeufe=t["verkaeufe"], calmar2=t2["calmar"],
                                                                                halten_faktor=hf, halten_markt=np.full(len(c), M.halten_pruefen), nachbarn=nb,
                                                                                nachbarn_ueber_halten=(nb > ziel[:, None]).sum(1)))


def ueber_nasdaq(welten: list, R_liste: list, N: dict) -> np.ndarray:
    """Calmar höher als A auf dem Nasdaq-100 (QQQ), 2013–2020 und in der langen Zeit seit QQQ, ohne Zins? (P,) bool. N aus nasdaq_vergleich."""
    zf = zinsfaktor(welten[0], R_liste[0]["zins"])
    ok = np.ones(len(welten), bool)
    for p, (von, bis) in N["zeiten"].items():
        ok &= calmars(welten, zf, von, bis, False)["calmar"] > N["a"][p]
    return ok


def nasdaq_vergleich(R: dict, df) -> dict:
    """A auf QQQ (Dollar, mit Dividenden). Die lange Zeit beginnt nach dem Vorlauf von QQQ."""
    from sim.suche.faktor import qqq
    q = qqq(df)
    w = welt(q, q, "A auf dem Nasdaq-100")
    zf = zinsfaktor(w, R["zins"])
    zeiten_ = {"pruefen": PRUEFEN, "lang": (erster_tag(w), BIS)}
    a = {p: pruefung._calmar(konto(w, gewichte_a(w), zf, *zz)) for p, zz in zeiten_.items()}
    return dict(zeiten=zeiten_, a=a, w=w, zf=zf, reihe=q)


# ---------------------------------------------------------------------------
# Arbeiter für Probe und Eichung
_G: dict = {}


def _init():
    d = roh()
    R = reihen(d)
    zz = zeitpunkte(R)
    _G.update(d=d, R=R, zz=zz, M=Markt(R, zz), E={"jahr": Erfinder(d), "fest": Erfinder(d, "fest")}, N=nasdaq_vergleich(R, quellen.lies_forschung("faktor/QQQ")))


def _stueck(auftrag) -> dict:
    """Ein Stapel erfundener Faktoren. auftrag: (Saat, Stücklänge, Aufschlag, Zahl, mit Gates, Beta je Jahr oder fest)."""
    saat, block, aufschlag, n, mit_gates, beta = auftrag
    if not _G:
        _init()
    rng = np.random.default_rng(saat)
    out = dict(x=[], gates=[], nasdaq=[], variante=[])
    for a in range(0, n, STAPEL):
        ds = [_G["E"][beta].ziehe(rng, block, aufschlag) for _ in range(min(STAPEL, n - a))]
        x = vorspruenge(ds, _G["M"], _G["zz"])
        out["x"].append(x)
        if mit_gates:
            _, v = probenwert(x[:, 0])                         # die Variante, die ohne Zins gewählt würde
            Rs = [reihen(d) for d in ds]
            g, nq = np.zeros(len(ds), bool), np.zeros(len(ds), bool)
            for j in np.unique(v):
                i = np.flatnonzero(v == j)
                welten = [variante(Rs[k], *VARIANTEN[j]) for k in i]
                g[i] = gates(welten, [Rs[k] for k in i], _G["M"])["alle"]
                nq[i] = ueber_nasdaq(welten, [Rs[k] for k in i], _G["N"])
            out["gates"].append(g)
            out["nasdaq"].append(nq)
            out["variante"].append(v)
    return {k: np.concatenate(v).tolist() for k, v in out.items() if v}


def ziehungen(block: int, aufschlag: float, n: int, saat, prozesse: int, mit_gates: bool = False, beta: str = "jahr") -> dict:
    teile = max(1, min(prozesse * 4, -(-n // STAPEL)))
    je = [n // teile + (i < n % teile) for i in range(teile)]
    auftraege = [(np.random.SeedSequence([*np.atleast_1d(saat), i]).generate_state(4), block, aufschlag, k, mit_gates, beta) for i, k in enumerate(je) if k]
    if prozesse > 1:
        with Pool(prozesse, initializer=_init) as pool:
            teile_ = pool.map(_stueck, auftraege)
    else:
        teile_ = [_stueck(a) for a in auftraege]
    return {k: np.concatenate([np.asarray(t[k]) for t in teile_]) for k in teile_[0]}


def marken(null: dict) -> dict:
    """Zinsannahme -> höchste der 95-%-Schwellen über beide Stücklängen."""
    return {z: max(float(np.quantile(probenwert(np.asarray(d["x"])[:, zi])[0], 1 - GRENZE, method="higher")) for d in null.values()) for zi, z in enumerate(("ohne Zins", "mit Zins"))}


def eichen(prozesse: int, n0: int = ZUEGE // 2, n1: int = EICH_ZUEGE, stufen=STUFEN) -> dict:
    """Schwellen aus eigenen Ziehungen ohne Aufschlag (nicht aus denen der Probe), dann Faktoren mit Aufschlag."""
    null = {s: ziehungen(b, 0.0, n0, [SAAT, 1, b], prozesse) for s, b in STUECKE.items()}
    mk = marken(null)
    out = dict(marke=mk, n0=n0, n1=n1, stufen={})
    for a in stufen:
        d = ziehungen(STUECKE["12 Wochen"], a, n1, [SAAT, 2, a], prozesse, mit_gates=True)
        x = np.asarray(d["x"])
        w0, w1 = probenwert(x[:, 0])[0], probenwert(x[:, 1])[0]
        probe = (w0 > mk["ohne Zins"]) & (w1 > mk["mit Zins"])
        besser = x.min(axis=(1, 3)).max(1) > 0              # irgendeine Variante vorn in beiden Zeiträumen und mit beiden Zinsannahmen
        g, nq = np.asarray(d["gates"], bool), np.asarray(d["nasdaq"], bool)
        out["stufen"][str(a)] = dict(probe_ohne=float((w0 > mk["ohne Zins"]).mean()), probe_mit=float((w1 > mk["mit Zins"]).mean()), probe=float(probe.mean()),
                                     gates=float(g.mean()), probe_und_gates=float((probe & g).mean()), alles=float((probe & g & besser & nq).mean()),
                                     vorsprung_pruefen=float(np.median(x[:, 0, :, 1].max(1))), vorsprung_lernen=float(np.median(x[:, 0, :, 0].max(1))))
        print(f"  Aufschlag {a} % im Jahr: " + ", ".join(f"{k} {v:.2f}" for k, v in out["stufen"][str(a)].items()), flush=True)
    return out


def probe(prozesse: int, H: dict, n: int = ZUEGE, beta: str = "jahr") -> dict:
    """beta="jahr" ist die angemeldete Probe. beta="fest" nur zur Information (siehe faktor.Erfinder)."""
    echt = np.asarray(H["vorsprung"])
    out = {}
    for s, b in STUECKE.items():
        d = ziehungen(b, 0.0, n, [SAAT, 3 if beta == "jahr" else 4, b], prozesse, beta=beta)
        x = np.asarray(d["x"])
        out[s] = {}
        for zi, z in enumerate(("ohne Zins", "mit Zins")):
            w = probenwert(x[:, zi])[0]
            e = float(probenwert(echt[zi])[0])
            out[s][z] = dict(echt=e, p=p_wert(e, w), mitte=float(np.median(w[np.isfinite(w)])) if np.isfinite(w).any() else None,
                             p95=float(np.quantile(w, 0.95, method="higher")), vorn_in_beiden=float(np.isfinite(w).mean()), n=n)
            print(f"  {s}, {z}: echt {e:.3f}, p {out[s][z]['p']:.4f}", flush=True)
    out["p"] = max(out[s][z]["p"] for s in STUECKE for z in ("ohne Zins", "mit Zins"))
    out["bestanden"] = bool(out["p"] <= GRENZE)
    return out


# ---------------------------------------------------------------------------
# Rechnen mit echten Daten
def _zeile(k: dict) -> dict:
    return {a: b for a, b in kennzahl_zeile(k).items() if a != "je_jahr"}


def rechnen() -> dict:
    d = roh()
    R = reihen(d)
    zz = zeitpunkte(R)
    M = Markt(R, zz)
    N = nasdaq_vergleich(R, quellen.lies_forschung("faktor/QQQ"))
    E = Erfinder(d)
    x = vorspruenge([d], M, zz)[0]
    k = waehle(x)
    tab, gate = {}, {}
    for v, (b, s) in enumerate(VARIANTEN):
        w = variante(R, b, s)
        zf, W = zinsfaktor(w, R["zins"]), gewichte_a(w)
        wf = welt(R[b], R[b])
        zfh = zinsfaktor(wf, R["zins"])
        tab[v] = {}
        for p, (von, bis) in {**zz[b], "nasdaq_lang": N["zeiten"]["lang"]}.items():
            for z in ZINS:
                tab[v][f"{p}|{z}"] = dict(variante=_zeile(konto(w, W, zf, von, bis, mit_zins=z)), a_markt=_zeile(konto(M.w, M.W, M.zf, von, bis, mit_zins=z)),
                                          halten_faktor=_zeile(halten(wf, zfh, von, bis, z)), halten_markt=_zeile(halten(M.w, M.zf, von, bis, z)))
        g = gates([w], [R], M)
        gate[v] = dict(tor={a: bool(b_[0]) for a, b_ in g["tor"].items()}, alle=bool(g["alle"][0]),
                       wert={a: (b_[0].tolist() if np.ndim(b_) > 1 else float(b_[0])) for a, b_ in g["wert"].items()})
        gate[v]["ueber_nasdaq"] = bool(ueber_nasdaq([w], [R], N)[0])
    nas = {p: {str(z): _zeile(konto(N["w"], gewichte_a(N["w"]), N["zf"], *zr, mit_zins=z)) for z in ZINS} for p, zr in N["zeiten"].items()}
    nas_halten = {p: _zeile(halten(N["w"], N["zf"], *zr)) for p, zr in N["zeiten"].items()}
    gewaehlt = k if k is not None else int(np.argmax(np.where(x[0].min(-1) > -np.inf, x[0].mean(-1), -np.inf)))
    H = dict(vorsprung=x.tolist(), kandidat=k, angesehen=gewaehlt, varianten=[f"{b}, Signal {s}" for b, s in VARIANTEN], tabelle=tab, gates=gate, nasdaq=nas, nasdaq_halten=nas_halten,
             nasdaq_zeiten={p: [str(pd_(a)), str(pd_(b))] for p, (a, b) in N["zeiten"].items()},
             zeiten={b: {p: [str(pd_(a)), str(pd_(c))] for p, (a, c) in z_.items()} for b, z_ in zz.items()},
             aufschlag_fest={n: {"ganz": Erfinder(d, "fest").echter_aufschlag(n), "2013–2020": Erfinder(d, "fest").echter_aufschlag(n, von=PRUEFEN[0])} for n in ("mom", "qual")},
             aufschlag={n: {"bis 2012": E.echter_aufschlag(n, bis=LERNEN_BIS), "2013–2020": E.echter_aufschlag(n, von=PRUEFEN[0]), "ganz": E.echter_aufschlag(n)} for n in ("mom", "qual")},
             gleichlauf=gleichlauf(E))
    H["pflicht"] = pflichtangaben(R, M, gewaehlt)
    H["krisen"] = krisen(R, M)
    H["jahre"] = jahrestabelle(R, M)
    protokoll.aufschreiben(FAMILIE, "rechnen", [{"basis": {"name": b, "signal": s}, **A} for b, s in VARIANTEN])
    return H


def pd_(t):
    return datum(t).date() if isinstance(t, (int, np.integer)) else (t.date() if hasattr(t, "date") else t)


def gleichlauf(E: Erfinder) -> dict:
    """Beta und Restschwankung (% im Jahr), Mittel über die Jahre: Was die erfundenen Faktoren vom echten übernehmen."""
    out = {}
    for n, t in E.teile.items():
        da = t["da"]
        jahre = np.unique(E.jahr[da])
        b = np.array([t["b"][np.flatnonzero((E.jahr == y) & da)[0]] for y in jahre])
        s = np.array([t["s"][np.flatnonzero((E.jahr == y) & da)[0]] for y in jahre])
        out[n] = dict(beta_mitte=float(np.median(b)), beta_min=float(b.min()), beta_max=float(b.max()), rest_schwankung=float(100 * np.median(s) * np.sqrt(E.je_jahr)))
    return out


def pflichtangaben(R: dict, M: Markt, v: int) -> dict:
    """Für die angesehene Variante: Startmonate, Nachbarn über Halten, Handel am selben Tag und einen Tag später (2013–2020, ohne Zins)."""
    b, s = VARIANTEN[v]
    w = variante(R, b, s)
    zf, W = zinsfaktor(w, R["zins"]), gewichte_a(w)
    wf = welt(R[b], R[b])
    zfh = zinsfaktor(wf, R["zins"])
    gut, n = 0, 0
    for j in range(2013, 2021):
        for m in range(1, 13):
            if (j, m) > (2020, 1):
                break
            von = f"{j}-{m:02d}-01"
            c = pruefung._calmar(konto(w, W, zf, von, BIS))
            ziel = max(pruefung._calmar(halten(wf, zfh, von, BIS)), pruefung._calmar(halten(M.w, M.zf, von, BIS)))
            gut += c > ziel
            n += 1
    verschoben = {}
    for name, X in (("am selben Tag (weiß den Schluss schon)", np.concatenate([W[1:], W[-1:]])), ("wie gerechnet", W), ("einen Tag später", np.concatenate([W[:1], W[:-1]]))):
        verschoben[name] = _zeile(konto(w, X, zf, *PRUEFEN))
    return dict(variante=v, startmonate=[gut, n], handelszeit=verschoben)


def krisen(R: dict, M: Markt) -> dict:
    """Größter Verlust in den großen Einbrüchen, aus durchlaufenden Konten (lange Zeit, ohne Zins)."""
    out = {}
    konten = {"A auf dem Gesamtmarkt": (M.w, M.W, M.zf, erster_tag(variante(R, MOM, "selbst"))), "Gesamtmarkt halten": (M.w, None, M.zf, erster_tag(variante(R, MOM, "selbst")))}
    for v, (b, s) in enumerate(VARIANTEN):
        w = variante(R, b, s)
        konten[f"A auf {b}, Signal {s}"] = (w, gewichte_a(w), zinsfaktor(w, R["zins"]), erster_tag(w))
    for b in (MOM, QUAL):
        w = welt(R[b], R[b])
        konten[f"{b} halten"] = (w, None, zinsfaktor(w, R["zins"]), erster_tag(variante(R, b, "selbst")))
    for name, (w, W, zf, von) in konten.items():
        k = halten(w, zf, von, BIS) if W is None else konto(w, W, zf, von, BIS)
        e, t = k["_konto"], k["_tage"]
        out[name] = {}
        for kn, a, z in KRISEN:
            i = (t >= tag(a)) & (t <= tag(z))
            if i.sum() < 5 or t[0] > tag(a):
                continue
            x = e[i] / e[np.flatnonzero(i)[0] - 1]
            out[name][kn] = float(100 * (x / np.maximum.accumulate(np.concatenate([[1.0], x]))[1:] - 1).min())
    return out


def jahrestabelle(R: dict, M: Markt) -> dict:
    """Jahresrenditen 2013–2020 (ohne Zins) für alle Varianten, A auf dem Markt und Halten."""
    out = {"A auf dem Gesamtmarkt": konto(M.w, M.W, M.zf, *PRUEFEN)["je_jahr"], "Gesamtmarkt halten": halten(M.w, M.zf, *PRUEFEN)["je_jahr"]}
    for b, s in VARIANTEN:
        w = variante(R, b, s)
        out[f"A auf {b}, Signal {s}"] = konto(w, gewichte_a(w), zinsfaktor(w, R["zins"]), *PRUEFEN)["je_jahr"]
    for b in (MOM, QUAL):
        w = welt(R[b], R[b])
        out[f"{b} halten"] = halten(w, zinsfaktor(w, R["zins"]), *PRUEFEN)["je_jahr"]
    return out


# ---------------------------------------------------------------------------
def etf() -> dict:
    """Echte Faktor-ETFs in Euro bis 2020, nur zur Ansicht: A auf dem ETF (Signal vom ETF selbst) gegen A auf dem passenden breiten ETF über dieselben
    Tage, dazu Halten. Vorlauf nur 200 Handelstage, sonst bliebe fast nichts."""
    from sim.suche.faktor import qqq as aus_kurs
    out = {}
    ohne_zins = lambda w: np.ones(w.T)
    for x, (name, breit) in ETFS.items():
        r, rb = (aus_kurs(quellen.lies_forschung("faktor/" + s)) for s in (x, breit))
        w, wb = welt(r, r, start=200), welt(rb, rb, start=1)
        von = erster_tag(w)
        out[x] = dict(name=name, breit=breit, von=str(von.date()), bis=str(datum(w.tage[-1]).date()),
                      a=_zeile(konto(w, gewichte_a(w), ohne_zins(w), von, BIS)), halten=_zeile(halten(w, ohne_zins(w), von, BIS)),
                      a_breit=_zeile(konto(wb, gewichte_a(wb), ohne_zins(wb), von, BIS)), halten_breit=_zeile(halten(wb, ohne_zins(wb), von, BIS)))
    return out


# ---------------------------------------------------------------------------
def siegel_darf(H: dict, P: dict | None) -> dict:
    """Die angemeldete Bedingung für das Siegel, Punkt für Punkt."""
    k = H["kandidat"]
    if k is None:
        return dict(kandidat=False, darf=False)
    g = H["gates"][k] if k in H["gates"] else H["gates"][str(k)]
    t = H["tabelle"][k] if k in H["tabelle"] else H["tabelle"][str(k)]
    besser_markt = all(t[f"{p}|False"]["variante"]["calmar"] > t[f"{p}|False"]["a_markt"]["calmar"] for p in ("pruefen", "lang"))
    b = dict(kandidat=True, gates=g["alle"], probe=bool(P and P["bestanden"]), besser_als_a_markt=besser_markt, besser_als_a_nasdaq=g["ueber_nasdaq"])
    b["darf"] = all(b.values())
    return b


def angemeldet(pfad: Path | None = None) -> bool:
    pfad = pfad or PROTOKOLL
    with pfad.open(encoding="utf-8") as f:
        return any(z["familie"] == IM_PROTOKOLL and z["wer"] == "Dilara" for z in csv.DictReader(f, delimiter=";"))


def schlicht(x):
    if isinstance(x, dict):
        return {str(k): schlicht(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [schlicht(v) for v in x]
    if isinstance(x, np.ndarray):
        return schlicht(x.tolist())
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else float(x)
    if isinstance(x, (np.integer, np.bool_)):
        return x.item()
    return x


def main(argv=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("schritt", choices=("eichen", "rechnen", "probe", "etf", "text", "alles"))
    a.add_argument("--prozesse", type=int, default=1)
    a = a.parse_args(argv)
    if a.schritt != "text" and not angemeldet(PROTOKOLL):
        print("Die Familie steht noch nicht im Suchprotokoll. Erst anmelden, dann rechnen.")
        return 1
    ordner = protokoll.ordner(FAMILIE)

    def sichern(name, d):
        (ordner / f"{name}.json").write_text(json.dumps(schlicht(d), ensure_ascii=False, indent=1), encoding="utf-8")

    def laden(name):
        return json.loads((ordner / f"{name}.json").read_text(encoding="utf-8"))
    t0 = time.time()
    if a.schritt in ("eichen", "alles"):
        sichern("eichung", eichen(a.prozesse))
    if a.schritt in ("rechnen", "alles"):
        sichern("rechnung", rechnen())
    if a.schritt in ("probe", "alles"):
        sichern("probe", probe(a.prozesse, laden("rechnung")))
        sichern("probe_fest", probe(a.prozesse, laden("rechnung"), n=ZUEGE // 2, beta="fest"))
    if a.schritt in ("etf", "alles"):
        sichern("etf", etf())
    if a.schritt in ("text", "alles"):
        from sim.suche.runde5_text import text
        H = laden("rechnung")
        P = laden("probe") if (ordner / "probe.json").exists() else None
        F = laden("probe_fest") if (ordner / "probe_fest.json").exists() else None
        print(text(H, laden("eichung"), P, laden("etf"), siegel_darf(H, P), F))
    print(f"fertig nach {time.time() - t0:.0f} s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    sys.exit(main())
