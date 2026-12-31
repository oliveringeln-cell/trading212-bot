"""Suche 8: der eine Blick auf die Kurse ab 2021, nur für den vorher festgeschriebenen Kandidaten.

  python -m sim.suche.runde8_siegel festschreiben   schreibt sim/suche/siegel/bitcoin_neben_a.json, nur wenn alle acht Bedingungen erfüllt sind. Danach committen und pushen
  python -m sim.suche.runde8_siegel oeffnen         prüft beide Quellen mit Kursen von Dezember 2020, holt dann die Bitcoin-Kurse ab 2021 und rechnet genau einmal
  python -m sim.suche.runde8_siegel text            Tabellen aus dem gespeicherten Ergebnis
  python -m sim.suche.runde8_siegel rueckblick      Warum? Was Bitcoin dem Konto im Jahr brachte und wann die tiefsten Rücksetzer waren. Liest nur gespeicherte Tagesverläufe

Der Rechenweg ist derselbe wie bis 2020: dieselben Funktionen aus bitcoin.py, zweiter_platz.py und runde8.py, nur mit späteren Kursen.
Bestanden ist der Kandidat mit Vorsprung über null, allen sechs Gates und höherem Calmar als A (voll und halb). Alles andere ist nur Bericht. Es steckt im selben
Lauf, weil es keinen zweiten gibt. Scheitert ein Teil davon, steht der Fehler im Ergebnis, die Hauptzahlen bleiben erhalten.
"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

from sim.suche import bitcoin as bc
from sim.suche import daten, protokoll, rechner, siegel
from sim.suche import zweiter_platz as zp
from sim.suche.runde6 import anteil, calmar, halten, schlicht
from sim.suche.runde6_text import GATES, mdc, p, tabelle, z
from sim.suche.runde8 import (A_VOLL, ABSTAND, ANDERE, FAMILIE, GANZ, GRENZE, KANDIDAT, PRUEFEN, REGELN, SAAT, STAPEL, STUECKE, VARIANTEN, ZEITEN, ZUEGE, Echt, Lage, a_calmar, andere_wege, einbrueche,
                              gates, startmonate, urteil, verluste, zeilen, zur_falschen_zeit)
from sim.suche.standbein import KOSTEN_A, KOSTEN_ETF, strecke
from sim.suche.welten import Korb, handelswelt
from sim.suche.zweiter_platz import KOSTEN, NUR_A, Platz, Wege

AB, NAME = daten.SIEGEL_AB, "ab 2021"
K = VARIANTEN[KANDIDAT]
TAKTIK = {"kandidat_a": {"einsatz": 50, "schwelle_punkte": 5}, "bitcoin": {"platz": 20, "laengen": (50, 150, 200), "fenster": 20, "ziel": 20, "schwelle_punkte": 2}}
TEILE = {"2021–2023": ("2021-01-01", "2023-12-31"), "2024–2026": ("2024-01-01", "2026-12-31")}
ETPS = {"VBTC.DE": "VanEck, 1,00 % im Jahr", "BTCE.DE": "Bitwise, 2,00 % im Jahr", "IB1T.DE": "iShares, 0,15 % im Jahr", "21BC.DE": "21Shares, 0,10 % im Jahr", "BTC1.DE": "Bitwise Core, 0,05 % im Jahr"}


def festschreiben():
    H, B, P, E = (protokoll.lade(FAMILIE, n) for n in ("haupt", "abschlag", "proben", "einzelheiten"))
    return _festschreiben(H, B, P, E)


def _festschreiben(H, B, P, E):
    u, i = urteil(H, B, P, E), KANDIDAT
    if not u["siegel_auf"]:
        raise siegel.SiegelFehler("Nicht alle acht Bedingungen erfüllt, das Siegel bleibt zu: " + ", ".join(k for k, v in u["bedingungen"].items() if not v))
    ps = {f"a, {s}": P["a"][s]["p"][GANZ][i] for s in STUECKE} | {"b": P["b"][K.name]["beide"]}
    b = H[GANZ]["1|0"]["bitcoin"]
    return siegel.festschreiben(FAMILIE, TAKTIK, dict(varianten=len(VARIANTEN), gates_bestanden=E["gates"][i]["alle"], p=max(ps.values()), p_grenze=GRENZE, zufall_bestanden=max(ps.values()) <= GRENZE, p_einzeln=ps,
                                                      bedingungen=u["bedingungen"], vorsprung=u["vorsprung"], pruefen={k: b[k][i] for k in ("monat", "dd", "calmar", "gleich", "vorsprung")} | {"a_calmar": E["a_calmar"], "calmar_halten": E["calmar_halten"]}))


# ---------------------------------------------------------------------------
def kurse_ab_2021(schluessel, bis: int, hole=bc._http, pause: float = 0.6) -> tuple[pd.DataFrame, int]:
    """Stundenkerzen 2011 bis `bis` am Stück. Die Kurse ab 2021 holt erst diese Funktion, und nur mit gültigem Schlüssel. Fehlende Stunden bekommen den letzten Kurs."""
    siegel.pruefe_schluessel(schluessel)
    a, b = pd.Timestamp(AB, tz="UTC"), pd.Timestamp(daten.datum(bis)).tz_localize("UTC") + pd.Timedelta(hours=23)
    d = bc.stundenkerzen(a, b, hole, pause, versuche=12)                          # ein Netzfehler darf den einen Blick nicht verbrauchen
    o = bc.ordner() / "versiegelt"
    o.mkdir(parents=True, exist_ok=True)
    d.to_csv(o / "BITSTAMP_1h_ab_2021.csv.gz", index_label="zeit", compression="gzip")
    d = pd.concat([bc.lies("BITSTAMP_1h"), d])
    voll = pd.date_range(d.index[0], b, freq="h")
    fehlt = len(voll) - len(d)
    d = d.reindex(voll)
    d["close"] = d["close"].ffill()
    d["open"] = d["open"].fillna(d["close"])
    return d, fehlt


def yahoo(symbol: str, von: str, bis: str) -> pd.DataFrame:
    import yfinance as yf
    d = yf.download(symbol, start=von, end=bis, interval="1d", auto_adjust=False, progress=False, multi_level_index=False)
    d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
    return d.rename(columns=str.lower)[["open", "close", "volume"]]


def vorab(hole=bc._http, kurse_etp=yahoo, pause: float = 0.6) -> None:
    """Vor dem einen Lauf: Antworten beide Quellen, und liefert Bitstamp noch dieselben Kurse wie auf der Platte? Gefragt wird nur nach Dezember 2020."""
    a, b = pd.Timestamp("2020-12-01", tz="UTC"), pd.Timestamp("2020-12-31 23:00", tz="UTC")
    neu, alt = bc.stundenkerzen(a, b, hole, pause), bc.lies("BITSTAMP_1h")
    alt = alt[alt.index >= a]
    if len(neu) != len(alt) or not all(np.allclose(neu[n].to_numpy(float), alt[n].to_numpy(float), rtol=1e-9) for n in ("open", "close")):
        raise SystemExit("Bitstamp liefert für Dezember 2020 andere Kurse als auf der Platte. Das Siegel bleibt zu.")
    n = next(iter(ETPS))
    if len(kurse_etp(n, "2020-12-01", "2020-12-31")) < 10:
        raise SystemExit(f"Yahoo liefert {n} für Dezember 2020 nicht. Das Siegel bleibt zu.")


def echtes_etp(st, soll: np.ndarray, d: pd.DataFrame) -> tuple[Wege, dict]:
    """Dieselbe Regel, aber mit den echten Xetra-Kursen eines ETP: Handel zur Eröffnung, Kontostand zum Schluss. Ohne frische Eröffnung zählt wie bei A der Schluss."""
    t = pd.DatetimeIndex(daten.kalender(st.tage))
    vor = d["close"][d.index < t[0]].dropna()
    c = d["close"].dropna().reindex(t, method="ffill").to_numpy(float)            # ohne Schlusskurs zählt der letzte davor
    o, u = d["open"].reindex(t).to_numpy(float), d["volume"].reindex(t).fillna(0).to_numpy(float)
    davor = np.concatenate([[vor.iloc[-1] if len(vor) else c[0]], c[:-1]])
    frisch = np.isfinite(o) & (u > 0) & (np.abs(o / davor - 1) > 1e-6)
    o = np.where(frisch, o, c)
    return Wege((o / davor)[:, None], (c / o)[:, None], soll), dict(ohne_eroeffnung=int((~frisch).sum()), ohne_kurs=int(d["close"].reindex(t).isna().sum()))


def bericht(f, *a) -> dict:
    try:
        return f(*a)
    except Exception as e:                                                      # der Rest des Laufs zählt, wiederholen darf man ihn nicht
        return dict(fehler=f"{type(e).__name__}: {e}")


def versiegelt(taktik: dict, schluessel, hole=bc._http, kurse_etp=yahoo, pause: float = 0.6, zuege: int = ZUEGE) -> dict:
    """Die eine Rechnung ab 2021."""
    siegel.pruefe_schluessel(schluessel)
    if taktik != TAKTIK:
        raise siegel.SiegelFehler("In der Datei steht eine andere Taktik als im Programm.")
    R = daten.reihen(schluessel)
    korb = Korb(handelswelt(R))
    ende = int(min(korb.welt.tage[-1], R["eur_je_usd"].tage[-1], R["nasdaq"].tage[-1]))
    bis = str(daten.datum(ende).date())
    d, fehlt = kurse_ab_2021(schluessel, ende, hole, pause)
    k = bc.kurse(d)
    st = strecke(R, NAME, korb, AB, bis, False)
    L = SimpleNamespace(R=R, echt=k, lang=st, st={NAME: st}, halten={NAME: halten(st)})
    w = {f: bc.wege(k, k.schritte, st, R, f * bc.GEBUEHR, REGELN) for f in (1, 2)}
    buch = zp.rechne(st, [NUR_A, K], w[1], buch=True)
    menge = np.divide(buch["zwei_nach"], buch["konto9"])[:, 0, 1]
    namen, andere = andere_wege(L, (AB, bis))
    out = dict(von=str(daten.datum(st.tage[0]).date()), bis=bis, handelstage=st.T, jahre=st.jahre, fehlende_stunden=fehlt, halten=L.halten[NAME] | {"calmar": float(calmar(L.halten[NAME]["monat"], L.halten[NAME]["dd"]))},
               a_calmar=a_calmar(L, st), haupt={}, anteil=dict(mittel=100 * float(menge.mean()), hoechstens=100 * float(menge.max()), dabei=float((menge > 0).mean())))
    for f in (1, 2):
        for zins in (False, True):
            c = (f * KOSTEN_A, f * KOSTEN[1])
            m, voll = zp.massstab(st, kosten=c, mit_zins=zins), zp.rechne(st, [A_VOLL], kosten=c, mit_zins=zins)
            r = {"mass": m | {"calmar": float(calmar(m["monat"], m["dd"]))}, "bitcoin": zeilen(st, [K], w[f], m, c, zins)[0]}
            r |= dict(zip(namen, zeilen(st, [K], andere, m, (c[0], f * KOSTEN_ETF), zins)))
            ruhig = Platz("halten", float(menge.mean()), 0, schwelle=K.schwelle * K.platz / float(menge.mean()))
            r["Bitcoin halten"] = zeilen(st, [ruhig], Wege(w[f].on, w[f].idt, np.ones((st.T, 1, 1))), m, c, zins)[0]
            r["A voll"] = dict(monat=float(voll["monat"][0, 0]), dd=float(voll["dd"][0, 0]), calmar=float(calmar(voll["monat"], voll["dd"])[0, 0]))
            mehr = zp.gleicher_ruecksetzer(st, [NUR_A], None, r["bitcoin"]["dd"], kosten=c, mit_zins=zins)          # A allein, so viel Einsatz, dass es genauso tief fällt
            r["A mit mehr Einsatz"] = dict(einsatz=mehr["lam"][0] / 2, monat=mehr["monat"][0])
            out["haupt"][f"{f}|{'zins' if zins else '0'}"] = r
    g = gates(L, w[1], [K], NAME)
    y, x = g["wert"], out["haupt"]["1|0"]["bitcoin"]
    out["gates"] = {n: bool(g[n][0, 0]) for n in ("calmar", "dd", "jahre", "nachbarn", "kosten2", "trades", "alle")} | {
        "werte": {n: float(y[n][0, 0]) for n in ("monat", "dd", "calmar", "calmar2", "jahre_plus", "verkaeufe", "nachbar_min")}, "nachbarn_einzeln": {n: float(c[0]) for _, n, c in y["nachbarn"]}}
    out["bestanden"] = {"Vorsprung vor A über null": bool(x["vorsprung"][0] > 0), "alle sechs Gates": out["gates"]["alle"], "höherer Calmar als A": bool(x["calmar"][0] > out["a_calmar"])}
    out["alles_bestanden"] = all(out["bestanden"].values())
    # ab hier nur Bericht
    jahr = daten.kalender(st.tage).year.to_numpy()
    enden = np.flatnonzero(np.concatenate([jahr[1:] != jahr[:-1], [True]]))

    def jahre():
        s = np.concatenate([np.ones((1, 2)), buch["konto"][enden, 0, :]])
        b = np.concatenate([[1.0], np.cumprod(w[1].on[:, 0] * w[1].idt[:, 0])[enden]])
        return {str(j): dict(mit_bitcoin=100 * (s[n + 1, 1] / s[n, 1] - 1), a_halb=100 * (s[n + 1, 0] / s[n, 0] - 1), bitcoin_in_euro=100 * (b[n + 1] / b[n] - 1)) for n, j in enumerate(jahr[enden])}

    def teile():
        o = {}
        for n, (a, b) in TEILE.items():
            i = np.flatnonzero((st.tage >= daten.tag(a)) & (st.tage <= daten.tag(b)))
            if len(i) > 250:
                s, q = st.teil(a, b), w[1].tage(slice(i[0], i[-1] + 1))
                m = zp.massstab(s)
                o[n] = {"mass": m, "bitcoin": zeilen(s, [K], q, m)[0]}
        return o

    def falsche_zeit():
        v = zur_falschen_zeit(st, Wege(w[1].on, w[1].idt, w[1].soll[:, :, :1]), [K], zp.massstab(st))[0, :, 0]
        return dict(zahl=len(v), kleinste=ABSTAND, p=anteil(v, float(x["vorsprung"][0])), mitte=float(np.median(v)), q95=float(np.quantile(v, 1 - GRENZE, method="higher")))

    def abschlag():
        zins, o = bc.zins_je_werktag(k, R), {}
        for a in (1.0, 0.5, 0.25, 0.0):
            c = bc.abschlag_fuer_anteil(k, zins, AB, bis, a)
            o[str(a)] = dict(mehrertrag=bc.mehrertrag(k, zins, AB, bis, c), anstieg=bc.anstieg(k, AB, bis, c), vorsprung=float(zp.vorsprung(st, [K], bc.wege(k, bc.abziehen(k, c), st, R))[0, 0]))
        return o

    def bitcoin_allein():
        s = k.schritte[bc._bereich(k, AB, bis)].sum(1)
        e = np.concatenate([[0.0], np.cumsum(s)])
        b, a, n = (np.cumprod(q) for q in (w[1].on[:, 0] * w[1].idt[:, 0], np.concatenate([[1.0], buch["konto"][1:, 0, 0] / buch["konto"][:-1, 0, 0]]), st.on * st.idt))
        i = np.arange(4, st.T, 5)
        gl = {t: float(np.corrcoef(np.diff(np.log(q[i])), np.diff(np.log(b[i])))[0, 1]) for t, q in (("Nasdaq", n), ("A", a))}
        return dict(schwankung=float(100 * s.std(ddof=1) * 252 ** 0.5), ruecksetzer=float(100 * (np.exp(e - np.maximum.accumulate(e)).min() - 1)), bester_tag=float(100 * np.expm1(s.max())), schlechtester_tag=float(100 * np.expm1(s.min())), gleichlauf=gl)

    def handelszeit():
        o = {}
        for n, art in (("17:30 desselben Tages", zp.zum_schluss), ("einen Handelstag später", zp.spaeter)):
            s, q = art(st, w[1])
            m = zp.massstab(s)
            o[n] = {"mass": m, "bitcoin": zeilen(s, [K], q, m)[0]}
        return o

    def etps():
        """Dieselbe Regel mit den echten Xetra-Kursen, ab dem zweiten Kurstag des ETP. Daneben derselbe Zeitraum mit den gerechneten Kursen."""
        o = {}
        for n in ETPS:
            def eines():
                kurse = kurse_etp(n, "2020-12-01", str(daten.datum(ende + 1).date()))
                kurse.to_csv(bc.ordner() / "versiegelt" / f"{n}.csv.gz", index_label="datum", compression="gzip")
                i = int(np.searchsorted(st.tage, daten.tag(kurse["close"].dropna().index[0]), side="right"))
                s, g = st.teil(daten.datum(st.tage[i]), bis), w[1].tage(slice(i, None))
                q, guete = echtes_etp(s, g.soll, kurse)
                m, r, r2 = zp.massstab(s), (q.on * q.idt)[:, 0], (g.on * g.idt)[:, 0]
                return dict(von=str(daten.datum(s.tage[0]).date()), handelstage=s.T, guete=guete, mass=m, etp=zeilen(s, [K], q, m)[0], gerechnet=zeilen(s, [K], g, m)[0], mal=float(r.prod()), mal_gerechnet=float(r2.prod()),
                            abstand_mitte=float(100 * np.median(np.abs(r / r2 - 1))), abstand_groesster=float(100 * np.abs(r / r2 - 1).max()))
            o[n] = bericht(eines)
        return o

    def monate():
        """Jeder Monat ab Januar 2021 ist einmal der Anfang, das Ende ist immer gleich, mindestens drei Jahre."""
        e = SimpleNamespace(zeit=lambda a, _: (st.teil(a, bis), w[1].tage(rechner.zeitraum(st.tage, a, bis))))
        return startmonate(L, e, AB[:7], str(np.datetime64(bis, "M") - 35))

    def seit_2013():
        s = strecke(R, "seit 2013", korb, PRUEFEN[0], bis, False)
        q, m = bc.wege(k, k.schritte, s, R), zp.massstab(s)
        b = zp.rechne(s, [NUR_A, K], q, buch=True)
        return dict(mass=m | {"calmar": float(calmar(m["monat"], m["dd"]))}, bitcoin=zeilen(s, [K], q, m)[0], a_calmar=a_calmar(L, s), not_aus={v.name: einbrueche(b["konto9"][:, 0, i], b["konto"][:, 0, i]) for i, v in enumerate((NUR_A, K))})

    def ohne_beste():
        s, y = bc._bereich(k, AB, bis), k.schritte.copy()
        y[s.start + np.argsort(k.schritte[s].sum(1))[-20:]] = 0.0
        return dict(vorsprung=float(zp.vorsprung(st, [K], bc.wege(k, y, st, R))[0, 0]))

    def ohne_aufschlag():
        """Probe (a) mit den Wochen dieser Jahre: neu gewürfelt, im Durchschnitt nur so gut wie der US-Geldmarkt. A bleibt echt."""
        s, (wochen, stunden) = bc._bereich(k, AB, bis), bc.topf(k, AB, bis)
        N = SimpleNamespace(kalender=bc.ab_montag(k, "2020-01-01"), wochen=wochen, stunden=stunden, zins_jahr=float(bc.zins_je_werktag(k, R)[s].sum() / (k.stunden[s].sum() / bc.JAHR_H)))
        o, m = dict(n=zuege), zp.massstab(st)
        for name, stueck in STUECKE.items():
            rng = np.random.default_rng([SAAT, 6, stueck])
            v = np.concatenate([zp.vorsprung(st, [K], bc.wege(N.kalender, Lage.erfunden(N, min(STAPEL, zuege - a), stueck, rng), st, R), m)[:, 0] for a in range(0, zuege, STAPEL)])
            o[name] = dict(p=anteil(v, float(x["vorsprung"][0])), mitte=float(np.median(v)), q95=float(np.quantile(v, 1 - GRENZE, method="higher")))
        return o

    def verlauf():
        """Tag für Tag auf die Platte (nicht ins Repo), für die unabhängige Gegenrechnung."""
        t = pd.DataFrame(dict(a_halb=buch["konto"][:, 0, 0], mit_bitcoin=buch["konto"][:, 0, 1], bitcoin_anteil=menge, soll=w[1].soll[:, 0, 0], nacht=w[1].on[:, 0], tag=w[1].idt[:, 0]), index=daten.kalender(st.tage))
        t.to_csv(bc.ordner() / "versiegelt" / "verlauf.csv.gz", index_label="datum", compression="gzip")
        return dict(tage=len(t))

    out |= dict(je_jahr=bericht(jahre), teile=bericht(teile), falsche_zeit=bericht(falsche_zeit), abschlag=bericht(abschlag), bitcoin=bericht(bitcoin_allein), handelszeit=bericht(handelszeit), etps=bericht(etps),
                startmonate=bericht(monate), seit_2013=bericht(seit_2013), ohne_beste_20_tage=bericht(ohne_beste), ohne_aufschlag=bericht(ohne_aufschlag), verlauf=bericht(verlauf),
                not_aus={q.name: einbrueche(buch["konto9"][:, 0, i], buch["konto"][:, 0, i]) for i, q in enumerate((NUR_A, K))}, verluste=bericht(verluste, st, buch, 1),
                auftraege=float((np.abs(buch["zwei_nach"][:, 0, 1] - buch["zwei9"][:, 0, 1]) > 1e-12).sum() / st.jahre))
    return schlicht(out)


# ---------------------------------------------------------------------------
def text(d: dict | None = None) -> str:
    d = siegel.lies(FAMILIE) if d is None else d
    if not d or not d["ergebnis"]:
        return "Das Siegel ist zu."
    e, ja = d["ergebnis"], {True: "ja", False: "**nein**"}
    h = e["haupt"]["1|0"]
    out = [f"Festgeschrieben {d['festgeschrieben']}, geöffnet {d['geoeffnet']}. Zeitraum {e['von']} bis {e['bis']}, {e['handelstage']} Handelstage, {e['fehlende_stunden']} Stunden ohne Kerze.", ""]
    out += tabelle(["Bedingung ab 2021", "erfüllt"], [[k, ja[v]] for k, v in e["bestanden"].items()])
    fall = {"1|0": "", "2|0": "doppelte Kosten", "1|zins": "mit Geldmarktzins auf freies Geld", "2|zins": "doppelte Kosten, mit Zins"}
    out += tabelle(["", "A halb", "A halb und Bitcoin, Größe aus dem Namen", "bei gleichem Rücksetzer", "Vorsprung", "A voll", "Größe"],
                   [[t or "wie gerechnet", mdc(x["mass"]["monat"], x["mass"]["dd"], x["mass"]["calmar"]), mdc(x["bitcoin"]["monat"][0], x["bitcoin"]["dd"][0], x["bitcoin"]["calmar"][0]), z(x["bitcoin"]["gleich"][0], 3), z(x["bitcoin"]["vorsprung"][0], 3, True),
                     mdc(**x["A voll"]), z(x["bitcoin"]["lam"][0])] for k, t in fall.items() for x in [e["haupt"][k]]])
    namen = [a for n in ANDERE for a in (n, n + ", nach der Regel")] + ["Bitcoin halten"]
    out += tabelle(["Etwas anderes im selben Platz", "Ø Monat bei gleichem Rücksetzer", "Vorsprung", "mit Zins"], [[n, z(h[n]["gleich"][0], 3), z(h[n]["vorsprung"][0], 3, True), z(e["haupt"]["1|zins"][n]["vorsprung"][0], 3, True)] for n in namen])
    mehr = h["A mit mehr Einsatz"]
    out += [f"A allein mit {z(100 * mehr['einsatz'][0], 1)} % Einsatz fällt so tief wie A halb mit Bitcoin (Größe aus dem Namen) und bringt {z(mehr['monat'][0], 3)} statt {z(h['bitcoin']['monat'][0], 3)} % im Monat.", ""]
    g = e["gates"]
    out += [f"Nasdaq halten: {mdc(**e['halten'])}. Höherer Calmar von A: {z(e['a_calmar'], 3)}.", ""] + tabelle(["Gate", "erfüllt"], [[t, ja[g[k]]] for k, t in GATES])
    out += [f"Calmar {z(g['werte']['calmar'], 3)}, bei doppelten Kosten {z(g['werte']['calmar2'], 3)}, schlechtester Nachbar {z(g['werte']['nachbar_min'], 3)}, Jahre im Plus {p(g['werte']['jahre_plus'])}, Verkäufe {int(g['werte']['verkaeufe'])}. Nachbarn: "
            + ", ".join(f"{k} {z(v)}" for k, v in g["nachbarn_einzeln"].items()) + ".", ""]
    for k in ("je_jahr", "teile", "seit_2013", "falsche_zeit", "ohne_aufschlag", "abschlag", "ohne_beste_20_tage", "startmonate", "bitcoin", "handelszeit", "etps", "not_aus", "verluste", "anteil", "auftraege", "verlauf"):
        out += [f"**{k}**: {_kurz(e[k])}", ""]
    return "\n".join(out)


def _kurz(x) -> str:
    if isinstance(x, dict):
        return "{" + ", ".join(f"{k}: {_kurz(v)}" for k, v in x.items()) + "}"
    if isinstance(x, list):
        return _kurz(x[0]) if len(x) == 1 else "[" + ", ".join(_kurz(v) for v in x) + "]"
    return z(x, 3) if isinstance(x, float) else str(x)


# ---------------------------------------------------------------------------
def rueckblick(t: pd.DataFrame, zahl: int = 4) -> dict:
    """Erklärt ein fertiges Ergebnis, rechnet keine Taktik. t: ein Handelstag je Zeile, Spalten a_halb, mit_bitcoin (Konten, Start bei 1), bitcoin_anteil, nacht und tag (Bitcoin in Euro)."""
    konten = ["a_halb", "mit_bitcoin"]
    ende = t[konten].assign(bitcoin=(t["nacht"] * t["tag"]).cumprod()).groupby(t.index.year).last()
    r = t[konten] / t[konten].shift(1, fill_value=1.0) - 1
    out = dict(beitrag=100 * float((r["mit_bitcoin"] - r["a_halb"]).sum()) / (((t.index[-1] - t.index[0]).days + 1) / 365.25), jahre=(100 * (ende / ende.shift(1, fill_value=1.0) - 1)).assign(anteil=100 * t["bitcoin_anteil"].groupby(t.index.year).mean()))
    for n in konten:
        k = pd.concat([pd.Series([1.0], index=[t.index[0] - pd.Timedelta(days=1)]), t[n]])
        dd, out[n] = k / k.cummax() - 1, []
        rest = dd.copy()
        while len(out[n]) < zahl and rest.min() < 0:                              # der tiefste, dann der tiefste außerhalb davon und so weiter
            tief = rest.idxmin()
            hoch, danach = k[:tief].idxmax(), dd.index[(dd.index > tief) & (dd >= 0)]
            out[n].append(dict(hoch=str(hoch.date()), tief=str(tief.date()), tiefe=100 * float(dd[tief]), wieder_oben=str(danach[0].date()) if len(danach) else "noch nicht"))
            rest[hoch:danach[0] if len(danach) else None] = 0.0
    return out


def spaeterer_handel(e: Echt) -> list[list[str]]:
    """Nur bis 2020. Wer später handelt, fällt auch mit A allein tiefer, und damit wächst der Vorsprung von selbst. Hier zählt deshalb überall der Rücksetzer von A um 9 Uhr."""
    out = []
    for n in ZEITEN:
        m9 = zp.massstab(e[n][0])
        for name, art in (("9 Uhr (Regel)", None), ("17:30 desselben Tages", zp.zum_schluss), ("einen Handelstag später", zp.spaeter)):
            s, q = e[n] if art is None else art(*e[n])
            a, b = zp.massstab(s), {k: float(v[0, 0]) for k, v in zp.rechne(s, [K], q).items() if k in ("monat", "dd")}
            gleich = float(zp.gleicher_ruecksetzer(s, [K], q, m9["dd"])["monat"][0, 0])
            out.append([n, name, *(mdc(x["monat"], x["dd"], float(calmar(x["monat"], x["dd"]))) for x in (a, b)), z(gleich, 3), z(gleich - m9["monat"], 3, True)])
    return out


def rueckblick_text() -> str:
    L = Lage(daten.reihen())
    e = Echt(L)
    st, w = e[GANZ]
    b = zp.rechne(st, [NUR_A, K], w, buch=True)
    t = {GANZ: pd.DataFrame(dict(a_halb=b["konto"][:, 0, 0], mit_bitcoin=b["konto"][:, 0, 1], bitcoin_anteil=np.divide(b["zwei_nach"], b["konto9"])[:, 0, 1], nacht=w.on[:, 0], tag=w.idt[:, 0]), index=daten.kalender(st.tage))}
    datei = bc.ordner() / "versiegelt" / "verlauf.csv.gz"
    out = ["**Späterer Handel bis 2020**, gemessen am Rücksetzer von A um 9 Uhr", ""] + tabelle(["Zeitraum", "Handel", "A halb", "A halb und Bitcoin", "Ø Monat bei diesem Rücksetzer", "Vorsprung"], spaeterer_handel(e))
    if datei.exists():                                                          # liegt nur dort, wo das Siegel geöffnet wurde
        t[NAME] = pd.read_csv(datei, index_col="datum", parse_dates=True)
    for n, x in t.items():
        r = rueckblick(x)
        out += [f"**{n}:** Bitcoin brachte dem Konto {z(r['beitrag'], 1, True)} % im Jahr (Summe der täglichen Unterschiede zu A halb).", ""]
        out += tabelle(["Jahr", "Bitcoin in Euro, nach Gebühr", "A halb und Bitcoin", "A halb", "Unterschied in Punkten", "Bitcoin im Konto, im Schnitt"],
                       [[j, f"{z(y['bitcoin'], 0, True)} %", f"{z(y['mit_bitcoin'], 1, True)} %", f"{z(y['a_halb'], 1, True)} %", z(y["mit_bitcoin"] - y["a_halb"], 1, True), f"{z(y['anteil'], 1)} %"] for j, y in r["jahre"].iterrows()])
        out += tabelle(["Konto", "Hoch", "Tief", "Rücksetzer", "wieder oben"], [[{"a_halb": "A halb", "mit_bitcoin": "A halb und Bitcoin"}[k], v["hoch"], v["tief"], z(v["tiefe"], 1) + " %", v["wieder_oben"]] for k in ("a_halb", "mit_bitcoin") for v in r[k]])
    return "\n".join(out)


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    schritt = ((argv if argv is not None else sys.argv[1:]) or ["text"])[0]
    if schritt == "festschreiben":
        print("Festgeschrieben:", festschreiben(), "\nJetzt committen und pushen, erst dann geht das Siegel auf.")
    elif schritt in ("oeffnen", "öffnen"):
        vorab()
        siegel.oeffnen(FAMILIE, versiegelt)
        print(text())
    elif schritt == "text":
        print(text())
    elif schritt in ("rueckblick", "rückblick"):
        print(rueckblick_text())
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
