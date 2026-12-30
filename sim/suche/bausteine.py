"""Bausteine: Eine Taktik ist eine Liste von Bausteinen mit Zahlen, z. B.

  {"trend": {"laengen": (50, 150, 200), "band": 0}, "schwankung": {"fenster": 20, "ziel": 15}, "schwelle": {"punkte": 10}}

Reihenfolge beim Rechnen, egal in welcher Reihenfolge sie notiert sind:
  1 Kern        trend | momentum | rotation     wie viel Prozent des Kontos in welche Anlage (mehrere Kerne: Mittelwert)
                geteilt | trend_je_anlage       Familien D und E, seit 2026-12-27 dazu, die anderen Bausteine sind unverändert
                warner                          Familien F, G, H, seit 2026-12-29: investiert, solange der Frühwarner nicht warnt
                branchen, a_und_branchen        Familien J und K, seit 2026-12-30: die stärksten US-Branchen, stehen in branchen.py und geteilt.py
  2 Schwankung  schwankung                      Einsatz kürzen, wenn der Markt stark schwankt
                warner_bremse                   Einsatz kürzen, solange der Frühwarner warnt (F, G, H)
  3 Ausweichen  ausweich                        freies Geld in Gold oder Anleihen, solange sie steigen
  4 Geldmarkt   geldmarkt                       der Rest in den Geldmarkt-ETF, solange er mehr bringt als er kostet
  5 Takt        takt                            nur wöchentlich oder monatlich entscheiden (fehlt = täglich)
  - Schwelle    schwelle                        gehört zum Rechner: erst handeln ab x Punkten Abstand

Alle Signale eines Handelstags stammen aus Schlusskursen VOR diesem Tag (siehe welten.py).
Neuer Baustein: Funktion schreiben und mit `registriere` anmelden, mehr ist nicht nötig.
"""
from __future__ import annotations

import json

import numpy as np

from sim.suche.daten import kalender

TAGE_JE_MONAT = 21
BAUSTEINE: dict[str, dict] = {}


def registriere(name: str, stufe: int, f, zahlen) -> None:
    """stufe 1: f(p, korb) -> Gewichte (T,K). stufe 2 bis 5: f(W, p, korb) -> neue Gewichte.
    zahlen: Funktion p -> Anzahl frei wählbarer Zahlen (für die Komplexitäts-Strafe)."""
    BAUSTEINE[name] = dict(stufe=stufe, f=f, zahlen=zahlen)


def schluessel(taktik: dict) -> str:
    """Eindeutiger Name einer Taktik (zum Zählen und Vergleichen)."""
    return json.dumps(taktik, sort_keys=True, ensure_ascii=False)


def aus_json(text_oder_dict) -> dict:
    d = json.loads(text_oder_dict) if isinstance(text_oder_dict, str) else text_oder_dict
    return {b: {k: tuple(v) if isinstance(v, list) else v for k, v in p.items()} for b, p in d.items()}


def zahlen(taktik: dict) -> int:
    return sum(int(BAUSTEINE[b]["zahlen"](p)) for b, p in taktik.items())


def schwelle(taktik: dict) -> float:
    return taktik.get("schwelle", {}).get("punkte", 0) / 100.0


def kurz(taktik: dict) -> str:
    """Lesbare Kurzform."""
    t = []
    for b, p in taktik.items():
        t.append(b + "(" + ", ".join(f"{k} {'/'.join(map(str, v)) if isinstance(v, tuple) else v}" for k, v in p.items()) + ")")
    return " + ".join(t)


# ---------------------------------------------------------------------------
# Rechenhilfen (jeder Wert nutzt nur Werte bis zu seinem eigenen Tag)
def gleitmittel(x: np.ndarray, n: int) -> np.ndarray:
    """Durchschnitt der letzten n Werte, leer solange nicht alle n da sind."""
    gut = np.isfinite(x)
    s = np.concatenate([[0.0], np.cumsum(np.where(gut, x, 0.0))])
    c = np.concatenate([[0], np.cumsum(gut)])
    m = np.full(len(x), np.nan)
    if len(x) >= n:
        voll = c[n:] - c[:-n] == n
        m[n - 1:] = np.where(voll, (s[n:] - s[:-n]) / n, np.nan)
    return m


def schwankung_je_jahr(x: np.ndarray, n: int) -> np.ndarray:
    """Standardabweichung der letzten n Tagesrenditen (Logarithmus, Stichprobe n-1) mal Wurzel 252, in %."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.concatenate([[np.nan], np.log(x[1:] / x[:-1])])
    m1, m2 = gleitmittel(r, n), gleitmittel(r * r, n)
    var = np.maximum(m2 - m1 * m1, 0.0) * n / (n - 1)
    return 100 * np.sqrt(var * 252)


def ueber_durchschnitt(x: np.ndarray, n: int, band: float = 0.0) -> np.ndarray:
    """1 = Aufwärtstrend. band in %: rein erst über Durchschnitt + band, raus erst unter Durchschnitt - band."""
    m = gleitmittel(x, n)
    with np.errstate(invalid="ignore"):
        if not band:
            return (x > m).astype(float)
        rein, raus = x > m * (1 + band / 100), x < m * (1 - band / 100)
    raus |= ~np.isfinite(m)
    i = np.where(rein | raus, np.arange(len(x)), 0)
    i = np.maximum.accumulate(i)
    return (rein[i]).astype(float)


def _am_handelstag(welt, k: int, x: np.ndarray, leer: float) -> np.ndarray:
    """Wert auf dem Signal-Kalender -> Wert, der an jedem Handelstag schon bekannt ist."""
    karte = welt.sig[k][1]
    return np.where(karte >= 0, x[np.maximum(karte, 0)], leer)


def trend(welt, k: int, n: int, band: float = 0.0) -> np.ndarray:
    return welt.merke(("trend", k, n, band), lambda: _am_handelstag(welt, k, ueber_durchschnitt(welt.sig[k][0], n, band), 0.0))


def schwankung(welt, k: int, n: int) -> np.ndarray:
    return welt.merke(("schw", k, n), lambda: _am_handelstag(welt, k, schwankung_je_jahr(welt.sig[k][0], n), np.nan))


def rendite(welt, tage: int) -> np.ndarray:
    """Rendite jeder Anlage über `tage` Handelstage bis zum Vortag (T,K), mit Dividenden, in der Währung der Welt."""
    def f():
        out = np.full((welt.T, welt.K), np.nan)
        if welt.T > tage + 1:
            out[tage + 1:] = welt.wert[tage:-1] / welt.wert[:-tage - 1] - 1
        return out
    return welt.merke(("rend", tage), f)


def staerke(welt, monate: tuple) -> np.ndarray:
    """Trendstärke: Mittel der Renditen über mehrere Monatslängen."""
    return welt.merke(("staerke", monate), lambda: sum(rendite(welt, TAGE_JE_MONAT * m) for m in monate) / len(monate))


# ---------------------------------------------------------------------------
# 1 Kern
def _kern_trend(p, korb):
    """Anteil der Durchschnitte, über denen der Schluss des Kern-Marktes liegt."""
    w = korb.welt
    W = np.zeros((w.T, w.K))
    W[:, korb.kern] = sum(trend(w, korb.kern, n, p.get("band", 0)) for n in p["laengen"]) / len(p["laengen"])
    return W


def _kern_momentum(p, korb):
    """Anteil der Rückblick-Längen (Monate), über die der Kern-Markt im Plus liegt."""
    w = korb.welt
    W = np.zeros((w.T, w.K))
    with np.errstate(invalid="ignore"):
        W[:, korb.kern] = sum((rendite(w, TAGE_JE_MONAT * m)[:, korb.kern] > 0).astype(float) for m in p["monate"]) / len(p["monate"])
    return W


def _kern_rotation(p, korb):
    """Die `anzahl` stärksten Risiko-Anlagen, jede nur, wenn sie den Filter besteht. Jeder Platz ist gleich groß."""
    w = korb.welt

    def f():
        M = staerke(w, p["monate"])
        with np.errstate(invalid="ignore"):
            if p["filter"] == "plus":
                gut = M > 0
            elif p["filter"] == "geldmarkt":
                g = M[:, korb.geld] if korb.geld is not None else np.zeros(w.T)
                gut = M > np.nan_to_num(g)[:, None]
            else:                                           # Schluss über dem 200-Tage-Durchschnitt
                gut = np.stack([trend_wert(w, k, 200) for k in range(w.K)], axis=1) > 0
        gestern = np.concatenate([np.zeros((1, w.K), bool), w.da[:-1]])
        gut = gut & np.isfinite(M) & gestern & w.da & korb.risiko
        plaetze = np.minimum(p["anzahl"], np.maximum((gestern & w.da & korb.risiko).sum(1), 1))
        S = np.where(gut, M, -np.inf)
        rang = np.argsort(np.argsort(-S, axis=1, kind="stable"), axis=1, kind="stable")
        nimm = gut & (rang < plaetze[:, None])
        if p.get("gewichtung", "gleich") == "gleich":
            return nimm / plaetze[:, None]
        s = np.stack([w.merke(("schw_wert", k, 63), lambda k=k: _verschoben(schwankung_je_jahr(w.wert[:, k], 63))) for k in range(w.K)], 1)
        kehr = np.where(nimm & (s > 0), 1 / np.where(s > 0, s, 1), 0.0)
        summe = kehr.sum(1, keepdims=True)
        return np.where(summe > 0, kehr / np.where(summe > 0, summe, 1), 0.0) * (nimm.sum(1) / plaetze)[:, None]
    return w.merke(("rotation", korb.ohne, tuple(sorted(p.items()))), f).copy()


def _verschoben(x):
    return np.concatenate([[np.nan], x[:-1]])


def trend_wert(w, k, n):
    """Trend auf dem Wert der Anlage in der Währung der Welt (nicht auf dem Heimatkurs)."""
    return w.merke(("trend_wert", k, n), lambda: np.nan_to_num(_verschoben(ueber_durchschnitt(w.wert[:, k], n))))


# Familie D: zwei Teil-Taktiken in einem Konto
KANDIDAT_A = {"trend": {"laengen": (50, 150, 200)}, "schwankung": {"fenster": 20, "ziel": 20}}     # Regeltext: taktik-suche-1.md, unverändert


def rotation_teil(p) -> dict:
    """Der andere Teil des Kontos: die Rotation aus Familie B, frei sind nur Rückblick und Zahl der Plätze."""
    return {"rotation": {"monate": p["monate"], "anzahl": p["anzahl"], "filter": "sma200", "gewichtung": "gleich"},
            "geldmarkt": {}, "takt": {"takt": "monat"}}


def fortschreiben(W):
    """An Tagen ohne Entscheidung (NaN) gilt die letzte Entscheidung davor."""
    return W[np.maximum.accumulate(np.where(np.isnan(W).any(1), 0, np.arange(len(W))))]


def _kern_geteilt(p, korb):
    """`anteil` % des Kontos laufen nach Kandidat A, der Rest nach der Rotation. Jeder Teil rechnet für sich, als wäre er
    ein eigenes Konto. Erst dann werden die Zielgewichte zusammengezählt. Freies Geld von A bleibt bar, wie im Regeltext."""
    a = p["anteil"] / 100
    return a * gewichte(KANDIDAT_A, korb) + (1 - a) * fortschreiben(gewichte(rotation_teil(p), korb))


# Familie E: Trend je Anlage
def _kern_trend_je_anlage(p, korb):
    """Jede Risiko-Anlage hat einen festen Platz: gleich groß oder nach 1 / Schwankung (63 Tage). Investiert ist davon der
    Anteil ihrer eigenen Durchschnitte, über denen sie liegt. Was frei bleibt, geht nicht an die anderen Anlagen."""
    w = korb.welt
    da = np.concatenate([np.zeros((1, w.K), bool), w.da[:-1]]) & w.da & korb.risiko
    if p["gewichtung"] == "gleich":
        gewicht = da.astype(float)
    else:
        s = np.stack([w.merke(("schw_wert", k, 63), lambda k=k: _verschoben(schwankung_je_jahr(w.wert[:, k], 63))) for k in range(w.K)], 1)
        with np.errstate(invalid="ignore"):
            gewicht = np.where(da & (s > 0), 1 / np.where(s > 0, s, 1), 0.0)
    summe = gewicht.sum(1, keepdims=True)
    W = gewicht / np.where(summe > 0, summe, 1)
    for k in range(w.K):
        W[:, k] *= sum(trend(w, k, n) for n in p["laengen"]) / len(p["laengen"])
    return W


# 2 Schwankung
def _schwankung(W, p, korb):
    """Einsatz = Anteil x min(1, Zielschwankung / gemessene Schwankung), je Anlage."""
    w = korb.welt
    for k in np.flatnonzero(korb.risiko):
        if (W[:, k] > 0).any():
            s = schwankung(w, k, p["fenster"])
            with np.errstate(invalid="ignore", divide="ignore"):
                W[:, k] *= np.where(np.isfinite(s), np.minimum(1.0, p["ziel"] / np.maximum(s, 1e-9)), 0.0)
    return W


# Familien F, G, H: Frühwarner aus einer anderen Quelle als dem Kurs (Reihen: warner.py)
WARNT_WENN = {"breite200": "unter", "breite50": "unter", "hochtief10": "unter", "aufschlag": "über", "anstieg": "über", "kurve": "unter",
              "angst": "über", "vix126": "über", "vixreal": "unter"}


def _warnung(p, korb) -> tuple[np.ndarray, np.ndarray]:
    """(warnt, bekannt) je Handelstag. Ohne Wert gibt es weder eine Warnung noch eine Entwarnung."""
    w, name = korb.welt, p["art"] + str(p.get("laenge", ""))
    werte, karte = w.warner[name]
    x = w.merke(("warner", name), lambda: np.where(karte >= 0, werte[np.maximum(karte, 0)], np.nan) if len(werte) else np.full(w.T, np.nan))
    with np.errstate(invalid="ignore"):
        return (x > p["grenze"] if WARNT_WENN[p["art"]] == "über" else x < p["grenze"]), np.isfinite(x)


def _kern_warner(p, korb):
    """Nur der Frühwarner: ganz investiert, solange er nicht warnt. Unbekannt = nicht investiert."""
    warnt, bekannt = _warnung(p, korb)
    W = np.zeros((korb.welt.T, korb.welt.K))
    W[:, korb.kern] = bekannt & ~warnt
    return W


def _warner_bremse(W, p, korb):
    """Bei Warnung bleibt vom Soll nur `rest` %. Unbekannt = keine Bremse."""
    W[_warnung(p, korb)[0]] *= p["rest"] / 100
    return W


# 3 Ausweichen
def _ausweich(W, p, korb):
    """Der freie Teil geht zu gleichen Teilen an die Ausweich-Anlagen, aber nur an die im Aufwärtstrend."""
    w = korb.welt
    ks = [k for k in (korb.rolle(a) for a in p["anlagen"]) if k is not None]
    if not ks:
        return W
    frei = np.maximum(1 - W.sum(1), 0.0)
    gestern = np.concatenate([np.zeros((1, w.K), bool), w.da[:-1]]) & w.da
    n = np.maximum(gestern[:, ks].sum(1), 1)
    laengen = (50, 150, 200) if p["filter"] == "drittel" else (p["filter"],)
    for k in ks:
        an = sum(trend_wert(w, k, m) for m in laengen) / len(laengen)
        W[:, k] += np.where(gestern[:, k], frei * an / n, 0.0)
    return W


# 4 Geldmarkt
def _geldmarkt(W, p, korb):
    """Rest in den Geldmarkt, wenn er in den letzten 63 Handelstagen mehr als eine Rundreise (0,1 %) gebracht hat."""
    if korb.geld is not None:
        w = korb.welt
        with np.errstate(invalid="ignore"):
            an = rendite(w, 63)[:, korb.geld] > p.get("huerde", 0.1) / 100
        W[:, korb.geld] = np.where(an & w.da[:, korb.geld], np.maximum(1 - W.sum(1), 0.0), 0.0)
    return W


# 5 Takt
def entscheidungstage(welt, takt: str) -> np.ndarray:
    """Erster Handelstag jeder Woche bzw. jedes Monats. An den anderen Tagen wird nicht gehandelt."""
    def f():
        k = kalender(welt.tage)
        x = k.year.to_numpy() * 100 + k.month.to_numpy() if takt == "monat" else (welt.tage + 3) // 7
        return np.concatenate([[True], x[1:] != x[:-1]])
    return welt.merke(("takt", takt), f)


def _takt(W, p, korb):
    W[~entscheidungstage(korb.welt, p["takt"])] = np.nan
    return W


registriere("trend", 1, _kern_trend, lambda p: len(p["laengen"]) + (1 if p.get("band") else 0))
registriere("momentum", 1, _kern_momentum, lambda p: len(p["monate"]))
registriere("rotation", 1, _kern_rotation, lambda p: len(p["monate"]) + 2 + (p.get("gewichtung", "gleich") != "gleich"))
registriere("schwankung", 2, _schwankung, lambda p: 2)
registriere("ausweich", 3, _ausweich, lambda p: len(p["anlagen"]) + 1)
registriere("geldmarkt", 4, _geldmarkt, lambda p: 1)
registriere("takt", 5, _takt, lambda p: 1)
registriere("schwelle", 9, lambda W, p, korb: W, lambda p: 1)
# Beide nutzen alle Anlagen des Korbs. Gezählt werden alle Zahlen beider Teile (auch die festen von A) plus der Anteil.
registriere("geteilt", 1, _kern_geteilt, lambda p: zahlen(KANDIDAT_A) + zahlen(rotation_teil(p)) + 1)
registriere("trend_je_anlage", 1, _kern_trend_je_anlage, lambda p: len(p["laengen"]) + 1)
for _b in ("geteilt", "trend_je_anlage"):
    BAUSTEINE[_b]["alle"] = True
registriere("warner", 1, _kern_warner, lambda p: 2)                     # Länge der Kennzahl und Grenze
registriere("warner_bremse", 2, _warner_bremse, lambda p: 3)            # dazu der Rest


# ---------------------------------------------------------------------------
def gewichte(taktik: dict, korb) -> np.ndarray:
    """Zielgewichte (T,K) für jeden Handelstag. NaN = heute keine Entscheidung."""
    kerne = [BAUSTEINE[b]["f"](p, korb) for b, p in taktik.items() if BAUSTEINE[b]["stufe"] == 1]
    if not kerne:
        raise ValueError("Taktik ohne Kern")
    W = kerne[0] if len(kerne) == 1 else sum(kerne) / len(kerne)
    for b, p in sorted(taktik.items(), key=lambda x: BAUSTEINE[x[0]]["stufe"]):
        if BAUSTEINE[b]["stufe"] > 1:
            W = BAUSTEINE[b]["f"](W, p, korb)
    return W


def nutzt(taktik: dict, korb) -> list[int]:
    """Risiko-Anlagen, die diese Taktik überhaupt halten kann (für den Vergleich mit einer festen Mischung)."""
    for b in taktik:
        if "klassen" in BAUSTEINE[b]:                           # Suche 4: nur Anlagen bestimmter Klassen, z. B. nur Branchen
            return [int(k) for k in np.flatnonzero(korb.risiko) if korb.welt.klassen[k] in BAUSTEINE[b]["klassen"]]
    if "rotation" in taktik or any(BAUSTEINE[b].get("alle") for b in taktik):
        return [int(k) for k in np.flatnonzero(korb.risiko)]
    ks = [korb.kern]
    for a in taktik.get("ausweich", {}).get("anlagen", ()):
        k = korb.rolle(a)
        if k is not None and k not in ks:
            ks.append(k)
    return ks
