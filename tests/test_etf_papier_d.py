"""Tests fuer Kandidat D „Geteiltes Konto“ im Papierhandel und fuer den Befehl `abend`. Ohne Netz.   python tests/test_etf_papier_d.py

Gerechnet wird mit Kunstkursen fuer alle sechs ETFs. Damit derselbe Fehler nicht auf beiden Seiten steckt, wird mit zwei Rechnungen
verglichen, die den heutigen Code des Papierhandels nicht benutzen:
  - sim/gegen/kandidat_d.py: die Gegenrechnung von D, nur nach dem Regeltext geschrieben (Dilaras Claude),
  - AltesKonto (Abschnitt 7): der Code vor dem Umbau vom 2026-12-30, fuer die vier Taktiken mit einem ETF.
Liegen echte Kurse auf dem Rechner (Ordner trading212-daten), kommen die Pruefpunkte aus dem Regeltext dazu (Abschnitt 11)."""
import contextlib
import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import types
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sim import etf_papier as ep
from sim import marketdata as md
from sim.gegen import kandidat_d as gegen_d
from sim.gegen.kandidat_a import signal as gegen_a
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, TAKTIKEN, GeteiltesKonto, H1Bremse, H1Drittel, Halten, ZuWenigDaten

WURZEL = Path(__file__).resolve().parent.parent
D = GeteiltesKonto()
SXR8, EXS1, GLD, IUSM, XEON = "SXR8.DE", "EXS1.DE", "4GLD.DE", "IUSM.DE", "XEON.DE"
ALLE = (NASDAQ, *D.etfs)
EINZEL = lambda: [t for t in TAKTIKEN() if len(t.etfs) == 1]           # die vier Taktiken von vorher
T = pd.Timestamp
n_ok = 0


def ok(was: str, bed: bool, info="") -> None:
    global n_ok
    assert bed, f"FEHLER: {was} {info}"
    n_ok += 1
    print(f"ok  {was}", flush=True)


def nahe(a, b, tol=1e-9):
    return abs(a - b) <= tol


TEMP = tempfile.TemporaryDirectory(prefix="etf_papier_d_", ignore_cleanup_errors=True)     # verschwindet am Ende von selbst


def ordner():
    return Path(tempfile.mkdtemp(dir=TEMP.name))


def berlin(tag, stunde=23, minute=35) -> datetime:
    """Uhrzeit in Berlin als UTC-Zeit. Ohne Angabe 23:35 Uhr, dann laeuft der Befehl `abend`."""
    return datetime.combine(date.fromisoformat(str(tag)), dtime(stunde, minute), ep.BERLIN).astimezone(timezone.utc)


# ---------------------------------------------------------------- Kunstkurse
def mit_wert(x, ex):
    """Spalte `wert`, wie Yahoo sie liefert: Schluss geteilt durch alle Ausschuettungen, die nach diesem Tag kamen."""
    teiler = np.ones(len(x))
    for tag, faktor in ex.items():
        teiler[x.index < T(tag)] *= faktor
    return x.assign(wert=x["close"] / teiler)


def markt(saat, luecken_bis="", von="2025-01-01", bis="2027-07-30"):
    """Kurse fuer alle sieben Reihen und die Ausschuettungen {ETF: {Tag: Faktor}}. Die Trends wechseln oft, und am letzten Handelstag
    jedes Monats springt ein ETF: So haengt die Rotation am letzten Kurs. Bis `luecken_bis` fehlen einzelne Tage."""
    rng = np.random.default_rng(saat)
    tage = pd.bdate_range(von, bis)
    n = len(tage)
    xetra, us = np.array([md.xetra_offen(d.date()) for d in tage]), np.array([d.year < 2026 or md.is_trading_day(d.date()) for d in tage])
    stufen = lambda werte, dauer: np.repeat(rng.choice(werte, n // dauer + 1), dauer)[:n]
    monatsende = [i for i in range(n) if xetra[i] and md.naechster_xetra_tag(tage[i].date()).month != tage[i].month]
    ndx = stufen([-0.0015, 0.0005, 0.002], 40) + rng.normal(0, 1, n) * stufen([0.006, 0.012, 0.022], 30)
    alle_zusammen = stufen([-0.0025, 0.0, 0.001], 60)            # Zeiten, in denen fast alles faellt: Dann ist der Geldmarkt dran
    k, ex = {}, {IUSM: {}}
    fehlt_schon = np.zeros(n, bool)
    for s in ALLE:
        r = {NASDAQ: ndx, NASDAQ_ETF: ndx + rng.normal(0, 0.003, n), XEON: stufen([0.00008, 0.0, -0.00002], 80)}.get(s)
        if r is None:
            r = alle_zusammen + stufen([-0.0012, 0.0003, 0.0016], 45) + rng.normal(0, 0.008, n)
        for j, i in enumerate(monatsende):
            if s == D.FUENF[j % 5]:
                r[i] += 0.09 if j % 3 else -0.09
        wert = 100 * np.exp(np.cumsum(r))
        if s == IUSM:                                    # Ausschuettung alle 47 Handelstage und am ersten Handelstag im Maerz und Juni
            for i in [*range(30, n, 47), *[i + 1 for i in monatsende if tage[i].month in (2, 5) and tage[i].year == 2027]]:
                while not xetra[i]:
                    i += 1
                ex[s][tage[i]] = 1 + float(rng.uniform(0.01, 0.03))
        teiler = np.cumprod([ex.get(s, {}).get(t, 1.0) for t in tage])
        zu = wert / teiler
        auf = np.r_[zu[0], zu[:-1]] / np.r_[1.0, teiler[1:] / teiler[:-1]] * np.exp(rng.normal(0, 0.0001 if s == XEON else 0.004, n))
        x = pd.DataFrame(dict(open=auf, high=np.maximum(auf, zu) * 1.001, low=np.minimum(auf, zu) * 0.999, close=zu, volume=1000.0), index=tage)
        x = x[us if s == NASDAQ else xetra]
        if s != NASDAQ:
            alt = rng.random(len(x)) < 0.05              # keine frische Eroeffnung: Yahoo setzt den Schluss vom Vortag ein
            x.loc[alt, "open"] = x["close"].shift(1)[alt]
            if luecken_bis:
                x.loc[(rng.random(len(x)) < 0.02) & (x.index <= T(luecken_bis)), "open"] = float("nan")
        if luecken_bis and s != NASDAQ:
            i = x.index.get_indexer(tage)
            weg = (rng.random(n) < 0.015) & (tage <= T(luecken_bis)) & xetra & ~fehlt_schon
            fehlt_schon |= weg | np.r_[False, weg[:-1]] | np.r_[weg[1:], False]      # nie zwei Luecken nebeneinander, auch nicht bei anderen
            x = x.drop(x.index[i[weg]])
        k[s] = x
    k[IUSM] = mit_wert(k[IUSM], ex[IUSM])
    return {s: x if "wert" in x else x.assign(wert=x["close"]) for s, x in k.items()}, ex


def gegenrechnung(k, von, bis):
    """Kandidat D nach sim/gegen/kandidat_d.py: (Orders, Kontokurve mit 1.000 Start, Soll je Handelstag)."""
    roh = {s: x.rename(columns=dict(open="Open", close="Close", wert="Adj Close")) for s, x in k.items()}
    m = gegen_d.baue_markt({s: roh[s] for s in gegen_d.ALLE}, ab="2000-01-01")
    soll, _ = gegen_d.soll_gesamt(m, gegen_a(roh[NASDAQ]["Close"]))
    e = gegen_d.simuliere(m, soll, von, bis)
    return sorted((str(tag.date()), s, art.upper()) for tag, s, art, *_ in e.auftraege), e.kurve * 1000, soll


def wie_gegenrechnung(k, kerzen, von, bis, tol=1e-9):
    """Konto k gegen die Gegenrechnung: dieselben Orders, und an jedem Tag derselbe Kontostand."""
    orders, kurve, _ = gegenrechnung(kerzen, von, bis)
    verlauf = pd.Series({T(t): v for t, v in k.verlauf})
    return sorted((o["datum"], o["etf"], o["seite"]) for o in k.orders) == orders and list(verlauf.index) == list(kurve.index) \
        and float((verlauf / kurve - 1).abs().max()) < tol


# ---------------------------------------------------------------- 1 Kalender und Abruf bei Yahoo
ok("Naechster Xetra-Tag: ueber Silvester, Ostern, Wochenende und US-Feiertag",
   [md.naechster_xetra_tag(date(*d)) for d in ((2026, 12, 30), (2026, 12, 31), (2027, 3, 25), (2027, 4, 30), (2027, 5, 28))]
   == [date(2027, 1, 4), date(2027, 1, 4), date(2027, 3, 30), date(2027, 5, 3), date(2027, 5, 31)])
eine_offen = lambda d: md.is_trading_day(d) or md.xetra_offen(d)
ok("Letzter fertiger Tag: am US-Feiertag 31.5.2027 zaehlt er nur, wenn Xetra-Tage mitzaehlen, und erst 90 Minuten nach US-Schluss",
   md.last_final_day(berlin("2027-05-31"), 90) == date(2027, 5, 28) and md.last_final_day(berlin("2027-05-31"), 90, eine_offen) == date(2027, 5, 31)
   and md.last_final_day(berlin("2027-05-31", 23, 25), 90, eine_offen) == date(2027, 5, 28))
ok("Letzter fertiger Tag: am Mittag des 4.1.2027 ist es Silvester, da war die US-Boerse offen. Fuer Xetra ist es der 30.12.",
   [md.last_final_day(berlin("2027-01-04", 12, 0), 90, *offen) for offen in ((), (md.xetra_offen,))] == [date(2026, 12, 31), date(2026, 12, 30)])

gefragt = []


def yahoo_antwort(syms, **kw):
    """So sieht die Antwort von yfinance aus: je Titel ein Block mit den Spalten Open, High, Low, Close, Adj Close, Volume.
    Die Titel mit deutschen Namen sind gestoert, der Name sagt, wie."""
    gefragt.append(kw)
    zu, leer = [100.0, 98.0, 98.5], float("nan")
    zeit = ["2026-11-18", "2026-11-19", "2026-11-20"] if kw["interval"] == "1d" else ["2026-11-20 08:00", "2026-11-20 08:05", "2026-11-20 08:10"]
    x = pd.DataFrame({"Open": zu, "High": zu, "Low": zu, "Close": zu, "Adj Close": [97.9, 98.0, 98.5], "Volume": 1.0}, index=pd.DatetimeIndex(zeit))
    gestoert = {"nur leere Zeilen": x * leer, "ohne Schluss": x.assign(Close=[100.0, 98.0, leer]), "Kurs 0": x.assign(Low=[100.0, 98.0, 0.0]),
                "Tag doppelt": pd.concat([x.iloc[2:] + 1, x]), "ohne Adj Close": x.drop(columns="Adj Close"),
                "mit Zeitzone": x.set_axis(x.index.tz_localize("Europe/Berlin") + pd.to_timedelta([0, 0, 5], unit="min"))}
    bloecke = {s: gestoert.get(s, x) for s in syms if s != "unbekannt"}
    return pd.concat(bloecke, axis=1) if bloecke else pd.DataFrame()


def hole(*syms, intervall="1d", **kw):
    antwort = md.download(list(syms), intervall, min_interval=0, **kw)
    return antwort if len(syms) > 1 else antwort[syms[0]]


echt_download = md.download
sys.modules["yfinance"] = types.SimpleNamespace(download=yahoo_antwort)
a, b = hole(IUSM, "unbekannt", "nur leere Zeilen", SXR8, wert=True), hole(IUSM)
ok("Abruf: Spalte `wert` = Adj Close nur auf Wunsch, die Kurse selbst bleiben unbereinigt",
   list(a[IUSM]["wert"]) == [97.9, 98.0, 98.5] and list(a[IUSM]["close"]) == [100.0, 98.0, 98.5] and list(b) == ["open", "high", "low", "close", "volume"]
   and list(hole("ohne Adj Close", wert=True)) == list(b) and all(x["auto_adjust"] is False for x in gefragt))
ok("Abruf: Kennt Yahoo einen Titel nicht oder liefert nur leere Zeilen, kommen die anderen trotzdem", set(a) == {IUSM, SXR8}, set(a))
ok("Abruf: ein Tag ohne Schlusskurs oder mit dem Kurs 0 zaehlt als fehlend", len(hole("ohne Schluss")) == len(hole("Kurs 0")) == 2)
ok("Abruf: Steht ein Tag doppelt da, gilt die letzte Zeile. Sortiert ist immer nach Datum", list(hole("Tag doppelt")["close"]) == [100.0, 98.0, 98.5])
ok("Abruf: Tageskerzen tragen nur das Datum, 5-Minuten-Kerzen die Uhrzeit in New York", list(hole("mit Zeitzone").index) == [T("2026-11-18"), T("2026-11-19"), T("2026-11-20")]
   and [(str(x.index.tz), x.index[0]) for x in (hole(IUSM, intervall="5m"), hole("mit Zeitzone", intervall="5m"))]
   == [("America/New_York", T("2026-11-20 08:00", tz=zone)) for zone in ("UTC", "Europe/Berlin")])
gefragt.clear()
hole(IUSM), hole(IUSM, period="2y"), hole(IUSM, start="2026-01-01")
ok("Abruf: Zeitraum oder erster Tag kommen bei Yahoo an", [(x.get("period"), x.get("start")) for x in gefragt] == [("1y", None), ("2y", None), (None, "2026-01-01")], gefragt)
try:
    hole("unbekannt")
    leer_gemeldet = False
except RuntimeError as fehler:
    leer_gemeldet = "keine Daten" in str(fehler)
ok("Abruf: eine leere Antwort ist ein Fehler, kein leeres Ergebnis", leer_gemeldet)
pausen, echt_zeit = [], md.time
md.time = types.SimpleNamespace(monotonic=echt_zeit.monotonic, sleep=pausen.append)
md.download([IUSM]), md.download([IUSM])
md.time = echt_zeit
ok("Abruf: zwischen zwei Abrufen liegt eine Minute, sonst sperrt Yahoo", len(pausen) == 2 and all(55 < x <= 60 for x in pausen), pausen)
del sys.modules["yfinance"]
wie = []
md.download = lambda syms, intervall, **kw: wie.append((intervall, kw)) or {}
p = ep.EtfPapier([], ordner())
p.holen([IUSM]), p.holen([IUSM], "2026-01-01"), p.holen_5m([IUSM])
md.download = echt_download
ok("Der Papierhandel holt die Tageskurse immer mit der Spalte `wert`",
   wie == [("1d", dict(wert=True, period="2y")), ("1d", dict(wert=True, start="2026-01-01")), ("5m", dict(period="60d"))], wie)


# ---------------------------------------------------------------- 2 Regel der Rotation, jeder Schritt einzeln
def reihen(anders=None, n=260, bis="2027-01-29"):
    """Schlusskurse fuer alle sieben Reihen, n Handelstage bis zum 29.1.2027 (letzter im Januar). Ohne Angabe konstant 100."""
    tage = pd.DatetimeIndex([d for d in pd.bdate_range("2025-06-01", bis) if md.xetra_offen(d.date())][-n:])
    return {s: pd.Series((anders or {}).get(s, [100.0] * n), index=tage, dtype=float) for s in ALLE}


def ab_hinten(n=260, **stellen):
    """Konstant 100, nur an einzelnen Stellen anders. m1 = letzter Tag, m127 = 126 Handelstage davor."""
    x = [100.0] * n
    for stelle, kurs in stellen.items():
        x[-int(stelle[1:])] = kurs
    return x


ok("Rotation: alles genau auf dem eigenen Durchschnitt -> kein ETF zugelassen, alles bar",
   D.rotation(reihen()) == ({}, {}) and D.ziel(reihen())[0] == {})
plaetze, staerke = D.rotation(reihen({SXR8: ab_hinten(m127=50, m1=101), EXS1: ab_hinten(m127=200, m1=101)}))
ok("Rotation: Staerke = letzter Wert gegen den Wert 126 Handelstage frueher, auch ein Minus ist zugelassen",
   nahe(staerke[SXR8], 101 / 50 - 1) and nahe(staerke[EXS1], 101 / 200 - 1) and plaetze == {SXR8: 0.15, EXS1: 0.15}, staerke)
ok("Rotation: der Durchschnitt geht ueber genau 200 Werte, der letzte zaehlt mit",
   D.rotation(reihen({SXR8: ab_hinten(m200=1000, m1=104)}))[1] == {} and list(D.rotation(reihen({SXR8: ab_hinten(m201=1000, m1=104)}))[1]) == [SXR8])
drei = reihen({SXR8: ab_hinten(m1=103), EXS1: ab_hinten(m1=105), GLD: ab_hinten(m1=104)})
ok("Rotation: von drei zugelassenen bekommen nur die zwei staerksten einen Platz",
   D.rotation(drei)[0] == {EXS1: 0.15, GLD: 0.15} and list(D.rotation(drei)[1]) == [EXS1, GLD, SXR8])
geld = lambda **stellen: D.rotation(reihen({XEON: ab_hinten(**stellen)}))[0]
ok("Geldmarkt: nur ueber 0,1 % Plus in genau 63 Handelstagen, dann beide freien Plaetze",
   geld(m1=100.11) == {XEON: 0.30} and geld(m1=100.09) == {} and geld(m64=99.0) == {XEON: 0.30} and geld(m63=99.0) == {} and geld(m65=99.0) == {})
ok("Geldmarkt: ist nur ein Platz frei, bekommt er einen", D.rotation(reihen({XEON: ab_hinten(m1=101), SXR8: ab_hinten(m1=101)}))[0] == {SXR8: 0.15, XEON: 0.15})
ohne_kurs = reihen({XEON: ab_hinten(m1=float("nan"), m2=101, m64=float("nan"), m65=100)})
ok("Geldmarkt: fehlt ihm ein Tag, gilt sein letzter Kurs weiter", D.rotation(ohne_kurs)[0] == {XEON: 0.30})
for n in (199, 200):
    try:
        D.rotation(reihen(n=n))
        assert n == 200
    except ZuWenigDaten:
        assert n == 199
ok("Rotation: unter 200 gemeinsamen Handelstagen keine Entscheidung", True)
fehlt_einer = reihen({SXR8: ab_hinten(m128=50, m1=101)})
fehlt_einer[GLD] = fehlt_einer[GLD].drop(fehlt_einer[GLD].index[-40])
ok("Handelstag ist nur ein Tag, an dem alle fuenf einen Kurs haben", nahe(D.rotation(fehlt_einer)[1][SXR8], 101 / 50 - 1))
nur_ndx = reihen({NASDAQ: list(np.linspace(100, 130, 260))})
ziel, text = D.ziel(nur_ndx)
ok("Teil A: genau 70 % vom Ziel des Kandidaten A", ziel == {NASDAQ_ETF: 0.7 * H1Bremse().ziel(nur_ndx)[0][NASDAQ_ETF]} and nahe(ziel[NASDAQ_ETF], 0.7))
beide = reihen({NASDAQ: list(np.linspace(100, 130, 260)), NASDAQ_ETF: ab_hinten(m1=110), SXR8: ab_hinten(m1=101)})
ziel, text = D.ziel(beide)
ok("Nasdaq-ETF: Teil A und ein Platz der Rotation zusammen", nahe(ziel[NASDAQ_ETF], 0.85) and ziel[SXR8] == 0.15 and len(ziel) == 2)
ok("Der Text nennt Teil A, den Monat und die Staerken", "Teil A 100% (Nasdaq 130:" in text and "Rotation 02/2027, zugelassen: SXRV.DE +10.0%, SXR8.DE +1.0%" in text, text)

# Fuer welchen Monat wird an diesem Abend entschieden? (letzter Kurs im Haus -> Monat des naechsten Handelstags)
abende_ = {"2026-12-24": 12, "2026-12-29": 12, "2026-12-30": 1, "2026-12-31": 1, "2027-01-04": 1, "2027-01-28": 1, "2027-01-29": 2,
           "2027-03-25": 3, "2027-03-31": 4, "2027-04-29": 4, "2027-04-30": 5, "2027-05-28": 5, "2027-05-31": 6}
ok("Monat: am Abend des letzten Handelstags gilt schon der neue, auch an Silvester, Ostern und am US-Feiertag",
   {tag: D.monat({"x": pd.Series([1.0], index=[T(tag)])}).month for tag in abende_} == abende_)
K, EX = markt(7)
entscheidung = {}
for tag in sorted(set(K[NASDAQ].index) | set(K[SXR8].index)):
    if tag >= T("2026-06-30"):
        schluss = ep.Konto(D).schlusskurse(K, tag)
        entscheidung.setdefault(str(D.monat(schluss).date())[:7], []).append(D.rotation(schluss))
ok("Ohne Gedaechtnis: jeden Abend neu gerechnet, kommt in jedem Monat immer dieselbe Entscheidung heraus",
   all(x == fall[0] for fall in entscheidung.values() for x in fall) and len(entscheidung) == 14 and len({str(f[0][0]) for f in entscheidung.values()}) >= 6,
   len(entscheidung))


# ---------------------------------------------------------------- 3 Umschichten je ETF
class Drei(Halten):
    """Drei ETFs, Schwelle 5 Punkte."""
    etfs, schwelle = ("A", "B", "C"), 0.05

    def ziel(self, schluss):
        return {}, "drei"


def ein_tag(bargeld, stueck, ziel_, kurs=100.0):
    """Ein Konto mit diesen Stuecken, morgens der Auftrag `ziel_`, alle Kurse gleich `kurs`."""
    x = pd.DataFrame(dict(open=kurs, high=kurs, low=kurs, close=kurs, volume=1.0), index=[T("2027-01-12")])
    k = ep.Konto(Drei())
    k.depot.bargeld, k.depot.stueck, k.depot.einstand = float(bargeld), dict(stueck), {s: 90.0 for s in stueck}
    k.auftrag = dict(ziel=ziel_, grund="t", signal_tag="x", erstellt="")
    k.tag_verarbeiten(T("2027-01-12"), {NASDAQ: x, "A": x, "B": x, "C": x})
    return k


k = ein_tag(490, {"A": 3.0, "B": 2.0, "C": 0.1}, {"A": 0.351, "B": 0.249})
ok("Regel 7: 5,1 Punkte daneben wird gehandelt, 4,9 Punkte nicht, Ziel 0 verkauft auch einen kleinen Rest",
   [(o["etf"], o["seite"]) for o in k.orders] == [("C", "VERKAUF"), ("A", "KAUF")] and k.depot.stueck["B"] == 2.0 and k.depot.stueck["C"] == 0.0
   and nahe(k.depot.stueck["A"], 3.51), k.depot.stueck)
ok("Regel 7: genau 5 Punkte daneben wird noch nicht gehandelt", ein_tag(1000, {}, {"A": 0.05}).orders == [])
k = ein_tag(100, {"C": 9.0}, {"A": 0.08, "B": 0.06, "C": 0.86})      # C liegt 4 Punkte ueber dem Ziel und bleibt, das Geld fehlt den anderen
teil = 100 / 1.0005 / 140                                            # noetig waeren 80 + 60 EUR, da sind 100 (abzueglich Kosten)
ok("Regel 8: Reicht das Geld nicht, werden alle Kaeufe im gleichen Verhaeltnis gekuerzt",
   nahe(k.depot.stueck["A"], 0.8 * teil) and nahe(k.depot.stueck["B"], 0.6 * teil) and nahe(k.depot.bargeld, 0.0) and k.depot.stueck["C"] == 9.0, k.depot.stueck)
k = ein_tag(0, {"B": 5.0, "C": 5.0}, {"A": 0.06, "B": 0.47, "C": 0.47})      # B und C liegen nur 3 Punkte ueber dem Ziel und bleiben
ok("Regel 8: Ist gar kein Geld frei, gibt es keine Order ueber 0 EUR", k.orders == [] and k.depot.stueck == {"B": 5.0, "C": 5.0}, k.orders)
k = ein_tag(0, {"C": 10.0}, {"A": 0.6, "B": 0.4})
ok("Regel 8: erst verkaufen, dann mit dem Erloes kaufen", [o["seite"] for o in k.orders] == ["VERKAUF", "KAUF", "KAUF"] and k.depot.stueck["C"] == 0.0
   and nahe(k.depot.stueck["A"] / k.depot.stueck["B"], 1.5) and 0.998 < k.depot.anteil("A") / 0.6 < 1.002 and nahe(k.depot.bargeld, 0.0))
ok("Bewertung und Gewinn stimmen: 1.000 EUR minus zweimal 0,05 %", nahe(k.depot.wert(), 1000 * 0.9995 / 1.0005, 1e-9) and nahe(k.orders[0]["gewinn_eur"], 999.5 - 900))
for geld_, stueck, boese in ((300, {"A": 7.0}, {"A": 0.7, "B": 0.4}), (1000, {}, {"A": -0.1})):      # A liegt schon genau auf 70 %
    try:
        ein_tag(geld_, stueck, boese)
        raise AssertionError(f"FEHLER: angenommen wurde {boese}")
    except ValueError:
        pass
ok("Mehr als 100 % oder weniger als 0 ist verboten, auch wenn nur ein ETF an der Reihe waere", True)


# ---------------------------------------------------------------- 4 Kerzen: Ersatz aus 5-Minuten-Kerzen, Spalte `wert`, Ausschuettungen
def fuenf(tag, uhrzeiten, kurse):
    zeiten = pd.DatetimeIndex([T(f"{tag} {u}", tz="Europe/Berlin").tz_convert("America/New_York") for u in uhrzeiten])
    return pd.DataFrame(dict(open=kurse, high=kurse, low=kurse, close=kurse, volume=1.0), index=zeiten, dtype=float)


ganz, kurz_ = fuenf("2027-01-12", ("09:05", "17:25"), (10, 11)), fuenf("2027-01-12", ("09:05", "15:10"), (20, 21))
g = ep.alle_tage_aus_5m({SXR8: ganz, IUSM: kurz_, EXS1: kurz_})
ok("IUSM, letzter Handel um 15:10 Uhr: gilt als ganzer Tag, weil die Antwort bei einem anderen ETF bis zum Schluss reicht",
   list(g[IUSM]["close"]) == [21.0] and list(g[SXR8]["close"]) == [11.0] and len(g[EXS1]) == 0)
ok("IUSM: reicht kein ETF bis zum Schluss, ist die Antwort unvollstaendig und der Tag fehlt", len(ep.alle_tage_aus_5m({SXR8: kurz_, IUSM: kurz_})[IUSM]) == 0)
voll = lambda tag, erste, letzte: len(ep.tage_aus_5m(fuenf(tag, (erste, letzte), (10, 11)))) == 1
ok("Ein ganzer Tag: erster Kurs bis 9:30 Uhr, letzter ab 17 Uhr, am 30.12. (Schluss 14 Uhr) ab 13:30 Uhr",
   voll("2027-01-12", "09:30", "17:00") and not voll("2027-01-12", "09:35", "17:00") and not voll("2027-01-12", "09:30", "16:55")
   and voll("2026-12-30", "09:05", "13:30") and not voll("2026-12-30", "09:05", "13:25"))

yahoo = pd.DataFrame(dict(open=[100, 101, 99, 98], high=1.0, low=1.0, close=[100, 102, 100, 99], volume=1.0, wert=[98, 99.96, 98, 99]),
                     index=pd.DatetimeIndex(["2027-02-01", "2027-02-02", "2027-02-04", "2027-02-08"]), dtype=float)       # Ausschuettung am 8.2. (2 %)
e = ep.mit_ersatz(yahoo, {"2027-02-02": [1, 1, 1, 1, 1], "2027-02-03": [103, 104, 102, 103, 7], "2027-02-09": [97, 97, 97, 97, 1]})
ok("Ersatz: fehlende Tage kommen dazu, Yahoos eigene Kerze gilt vor der nachgebauten",
   [str(x.date())[5:] for x in e.index] == ["02-01", "02-02", "02-03", "02-04", "02-08", "02-09"] and list(e["close"]) == [100, 102, 103, 100, 99, 97])
ok("Ersatz: der Wert folgt dem naechsten Tag (vor der Ausschuettung 2 % weniger), am neuesten Tag ist er der Schluss",
   nahe(e["wert"].iloc[2], 103 * 0.98) and e["wert"].iloc[-1] == 97 and list(ep.ausschuettungen(e).index) == [T("2027-02-08")])
nach_split = yahoo.assign(open=yahoo["open"] / 10, close=yahoo["close"] / 10, wert=yahoo["wert"] / 10)
ok("Ersatz: nach einem Split passt die gemerkte Kerze nicht mehr und faellt weg", len(ep.mit_ersatz(nach_split, {"2027-02-03": [103, 104, 102, 103, 7]})) == 4)
ok("Ersatz: faellt der Kurs danach langsam um mehr als 20 %, ist das kein Split, die Kerze bleibt",
   len(ep.mit_ersatz(yahoo.assign(close=[100, 102, 90, 75]), {"2027-02-03": [103, 104, 102, 103, 7]})) == 5)
ok("Ersatz: geht auch ohne die Spalte `wert`", list(ep.mit_ersatz(yahoo.drop(columns="wert"), {"2027-02-03": [103, 104, 102, 103, 7]}).columns) == ep.KERZE)
rest = yahoo.assign(wert=yahoo["close"] * [1, 1.0000008, 1, 1])
ok("Ausschuettung: Faktor stimmt, Rundungsreste zaehlen nicht, ohne `wert` gibt es keine",
   nahe(ep.ausschuettungen(yahoo).iloc[0], 1 / 0.98) and len(ep.ausschuettungen(rest)) == 0 and len(ep.ausschuettungen(yahoo.drop(columns="wert"))) == 0)
ok("Werte: ohne die Spalte `wert` gelten die Schlusskurse", ep.werte(yahoo.drop(columns="wert")).equals(yahoo["close"]) and ep.werte(yahoo).equals(yahoo["wert"]))


# ---------------------------------------------------------------- 5 Ausschuettungen im Konto
class Fest(Halten):
    """Haelt IUSM mit festem Anteil. anteile: {ab Tag: Anteil}, wirkt am naechsten Handelstag."""
    etfs, signale, historie, schwelle, schuettet_aus = (IUSM,), (NASDAQ, IUSM), 1, 0.05, (IUSM,)

    def __init__(self, anteile):
        super().__init__("fest")
        self.anteile = {T(t): x for t, x in anteile.items()}

    def ziel(self, schluss):
        heute = schluss[NASDAQ].index[-1]
        return {IUSM: [x for t, x in self.anteile.items() if t <= heute][-1]}, "fest"


def iusm(ex, gemeldet_ab="", tage=("2027-02-01", "2027-02-26")):
    """IUSM ohne jede Schwankung, nur die Ausschuettung `ex` {Tag: Faktor} bewegt den Kurs. gemeldet_ab: vorher kennt Yahoo sie nicht."""
    x = pd.DataFrame(dict(open=100.0, high=100.0, low=100.0, close=100.0, volume=1.0), index=pd.bdate_range(*tage))
    for tag, faktor in ex.items():
        x.loc[x.index >= T(tag), ["open", "high", "low", "close"]] /= faktor

    def bis(heute):
        y = x[x.index <= heute]
        return {NASDAQ: x.assign(close=100.0), IUSM: mit_wert(y, {t: f for t, f in ex.items() if T(t) <= heute and heute >= T(gemeldet_ab or t)})}
    return bis


def abend_fuer_abend(taktik, kurse, tage=("2027-02-01", "2027-02-26")):
    k = ep.Konto(taktik)
    for tag in pd.bdate_range(*tage):
        k.tag_verarbeiten(tag, kurse(tag))
    return k


halb = {"2027-02-01": 0.5}
EXTAG = {"2027-02-10": 1.02}
k = abend_fuer_abend(Fest(halb), iusm(EXTAG))
stand = dict(k.verlauf)
ok("Ausschuettung: Der Kurs faellt um 2 %, das Konto bleibt gleich", len(k.orders) == 1 and nahe(stand["2027-02-09"], stand["2027-02-10"]) and nahe(stand["2027-02-26"], stand["2027-02-02"])
   and nahe(k.depot.stueck[IUSM], 5.0 * 1.02) and nahe(k.depot.einstand[IUSM], 100.05 / 1.02) and len(k.ausschuettungen) == 1, k.ausschuettungen)
letzter = T("2027-02-26")
ok("Derselbe Tag noch einmal: zaehlt nicht doppelt", k.tag_verarbeiten(letzter, iusm(EXTAG)(letzter)) == [] and len(k.verlauf) == len(stand))
spaet = abend_fuer_abend(Fest(halb), iusm(EXTAG, gemeldet_ab="2027-02-15"))
ok("Yahoo meldet sie erst drei Handelstage spaeter: danach stimmt das Konto auf den Cent", nahe(dict(spaet.verlauf)["2027-02-12"], stand["2027-02-12"] - 5 * (100 - 100 / 1.02))
   and nahe(spaet.depot.wert(), k.depot.wert()) and nahe(spaet.depot.stueck[IUSM], k.depot.stueck[IUSM]))
# Am Morgen des 10.2. waren 5 Stueck da. Noch am selben Tag oder am 11.2. wird fast alles verkauft: Die Ausschuettung steht trotzdem allen 5 zu.
for ab, verkauft_am in (("2027-02-09", "2027-02-10"), ("2027-02-10", "2027-02-11")):
    raus = abend_fuer_abend(Fest({**halb, ab: 0.1}), iusm(EXTAG, gemeldet_ab="2027-02-15"))
    assert [o["datum"] for o in raus.orders] == ["2027-02-02", verkauft_am] and nahe(raus.ausschuettungen[0][3], 5.0 * 0.02), (ab, raus.ausschuettungen)
ok("Zu spaet gemeldet und dazwischen verkauft: es zaehlen die Stuecke vom Morgen des Ausschuettungstags", True)
am_tag = abend_fuer_abend(Fest({"2027-02-01": 0.0, "2027-02-09": 0.5}), iusm(EXTAG))
ok("Erst am Tag der Ausschuettung gekauft: es gibt nichts", [o["datum"] for o in am_tag.orders] == ["2027-02-10"] and am_tag.ausschuettungen[0][3] == 0.0
   and nahe(am_tag.depot.wert(), 1000 - 0.25))
weg = abend_fuer_abend(Fest({**halb, "2027-02-09": 0.0}), iusm(EXTAG))
ok("Am Tag der Ausschuettung verkauft: Sie gehoert noch dem Konto, verkauft wird alles", weg.depot.stueck[IUSM] == 0.0 and nahe(weg.orders[1]["stueck"], 5.1)
   and nahe(weg.depot.wert(), 1000 - 0.25 - 0.25))
kurse_a, kurse_b = iusm(EXTAG), iusm({"2027-02-11": 1.02})
verschoben = abend_fuer_abend(Fest(halb), lambda tag: kurse_a(tag) if tag <= T("2027-02-12") else kurse_b(tag))
ok("Yahoo verschiebt den Tag nachtraeglich um eins: Sie zaehlt trotzdem nur einmal", len(verschoben.ausschuettungen) == 1 and nahe(verschoben.depot.stueck[IUSM], 5.1))
zwei = abend_fuer_abend(Fest(halb), iusm({"2027-02-05": 1.02, "2027-02-22": 1.01}))
ok("Zwei Ausschuettungen im Abstand von 17 Tagen zaehlen beide", nahe(zwei.depot.stueck[IUSM], 5 * 1.02 * 1.01) and nahe(zwei.depot.wert(), 999.75))


class Zwei(Halten):
    """Haelt IUSM und SXR8, beide schuetten aus. Am 11.2. wird die Haelfte von SXR8 verkauft."""
    etfs, schwelle, schuettet_aus = (IUSM, SXR8), 0.05, (IUSM, SXR8)

    def ziel(self, schluss):
        return {IUSM: 0.4, SXR8: 0.4 if schluss[NASDAQ].index[-1] < T("2027-02-10") else 0.2}, "zwei"


kurse_i, kurse_s = iusm(EXTAG, gemeldet_ab="2027-02-15"), iusm({"2027-02-12": 1.03})      # die vom 10.2. kommt erst nach der vom 12.2. an
paar = abend_fuer_abend(Zwei(), lambda tag: {**kurse_i(tag), SXR8: kurse_s(tag)[IUSM]})
verkauft = [o["stueck"] for o in paar.orders if (o["datum"], o["etf"], o["seite"]) == ("2027-02-11", SXR8, "VERKAUF")]
ok("Zwei ETFs schuetten kurz nacheinander aus: Jede zaehlt fuer ihren ETF, die Orders des anderen stoeren nicht", len(paar.orders) == 3
   and nahe(paar.depot.stueck[IUSM], 4 * 1.02) and nahe(paar.depot.stueck[SXR8], (4 - verkauft[0]) * 1.03) and nahe(paar.depot.wert(), 1000 - sum(o["kosten_eur"] for o in paar.orders), 1e-6),
   (paar.depot.stueck, paar.depot.wert()))


# ---------------------------------------------------------------- 6 Kuenstliches Yahoo und der Befehl `abend`
class Welt:
    """Liefert nur, was zur Uhrzeit `jetzt` schon bekannt ist. Der laufende Tag hat einen falschen (vorlaeufigen) Schlusskurs, damit
    auffaellt, wenn ihn jemand benutzt. `warten` stellt nur die Uhr vor."""

    def __init__(self, kurse, ex, jetzt=None):
        self.k, self.ex, self.jetzt = kurse, ex, jetzt
        self.fehlt = {}                                  # {(ETF, Tag): Uhrzeit, ab der die Tageskerze doch noch kommt. None = nie}
        self.mit_5m, self.duenn = True, ()               # duenn: Tage, an denen IUSM nach 15:10 Uhr nicht mehr gehandelt wurde
        self.ab_5m, self.ohne_5m = None, ()              # bis zu dieser Uhrzeit scheitert der Abruf. Mit ohne_5m fehlen in der Antwort nur diese ETFs
        self.abrufe, self.abrufe_5m, self.pausen = 0, 0, []
        self.umbau = self.umbau_5m = lambda s, x: x

    def holen(self, syms, start=None):
        self.abrufe += 1
        jetzt = self.jetzt.astimezone(ep.BERLIN)
        heute, out = T(jetzt.date()), {}
        for s in syms:
            x = self.k[s][(self.k[s].index <= heute) & (self.k[s].index >= T(start or 0))]
            x = mit_wert(x, {t: f for t, f in self.ex.get(s, {}).items() if t <= heute})
            if x.index[-1] == heute and jetzt.hour < (22 if s == NASDAQ else 18):
                x.iloc[-1, x.columns.get_loc("close")] *= 1.13
            x = x.drop([T(t) for (etf, t), ab in self.fehlt.items() if etf == s and T(t) in x.index and not (ab and self.jetzt >= ab)])
            if len(x):
                out[s] = self.umbau(s, x)
        return out

    def holen_5m(self, syms):
        """Fuenf-Minuten-Kerzen der letzten 60 Tage: erste = Eroeffnung, letzte = Schluss."""
        self.abrufe_5m += 1
        gestoert = bool(self.ab_5m) and self.jetzt < self.ab_5m
        if not self.mit_5m or (gestoert and not self.ohne_5m):
            raise RuntimeError("Yahoo liefert keine 5-Minuten-Kerzen")
        heute, out = T(self.jetzt.astimezone(ep.BERLIN).date()), {}
        for s in [s for s in syms if not (gestoert and s in self.ohne_5m)]:
            x, teile = self.k[s], []
            for t, r in x[(x.index <= heute) & (x.index > heute - timedelta(days=60))].iterrows():
                ende = "13:55" if (t.month, t.day) == (12, 30) else "15:10" if s == IUSM and str(t.date()) in self.duenn else "17:25"
                teile.append(fuenf(t.date(), ("09:05", ende), (r.open, r.close)))
            out[s] = self.umbau_5m(s, pd.concat(teile))
        return out

    def uhr(self):
        return self.jetzt

    def warten(self, sekunden):
        self.pausen.append(round(sekunden))
        self.jetzt += timedelta(seconds=sekunden)

    def abend(self, wohin, tag=None, minuten=240, **uhrzeit):
        """Der Befehl `abend` an diesem Tag um 23:35 Uhr. Rueckgabe: Exit-Code."""
        if tag:
            self.jetzt = berlin(tag, **uhrzeit)
        self.pausen, self.abrufe = [], 0
        with contextlib.redirect_stdout(io.StringIO()) as self.schirm:
            return ep.abend(minuten, wohin, self.holen, self.holen_5m, self.uhr, self.warten)


def konto(wohin, key="d_geteilt"):
    return json.loads((wohin / key / "konto.json").read_text(encoding="utf-8"))


protokoll = lambda wohin: (wohin / "abend.log").read_text(encoding="utf-8")
zeilen_von = lambda tabelle: [z[2:].split(" | ")[0] for z in tabelle.splitlines() if z.startswith("| ")]      # erste Spalte: Kopf, dann je Taktik eine
JE_TAKTIK = ["Taktik", *(t.titel for t in TAKTIKEN())]
staende = lambda wohin: {t.key: konto(wohin, t.key)["letzter_tag"] for t in TAKTIKEN()}
alle_bis = lambda wohin, tag: set(staende(wohin).values()) == {tag}

w, o = Welt(K, EX), ordner()
ok("abend, tagsueber zum ersten Mal: nichts zu tun, kein Abruf, das Protokoll sagt, ab wann", w.abend(o, "2027-01-11", stunde=14, minute=0) == 0 and w.abrufe == 0
   and not (o / "d_geteilt").exists() and "Nichts zu tun. Noch nicht gestartet: " in protokoll(o) and "ab 23:30 Uhr" in protokoll(o), protokoll(o))
ok("abend, erster Abend: alle fuenf Konten starten, Exit-Code 0", w.abend(o, "2027-01-11") == 0 and alle_bis(o, "2027-01-11") and w.abrufe == 1
   and "2027-01-11 23:35:00 d_geteilt: gestartet mit 1000 EUR" in protokoll(o) and "Fertig. Alle Konten sind bis 2027-01-11 abgerechnet." in protokoll(o) and w.schirm.getvalue().splitlines() == protokoll(o).splitlines()[1:])
ok("Beim Start merkt sich das Konto den Schlusskurs jedes ETF: Daran faellt ein Split schon am ersten Handelstag auf",
   konto(o)["depot"]["kurs"] == {s: K[s].at[T("2027-01-11"), "close"] for s in D.etfs} and set(konto(o)["depot"]["kurs_tag"].values()) == {"2027-01-11"})
ok("abend, noch einmal am selben Abend: nichts zu tun, kein Abruf", w.abend(o) == 0 and w.abrufe == 0
   and protokoll(o).splitlines()[-1].endswith("Nichts zu tun. Alle Konten sind bis 2027-01-11 abgerechnet."), protokoll(o).splitlines()[-1])

# IUSM kommt erst zwei Stunden spaeter, 5-Minuten-Kerzen gibt es an diesem Abend nicht
w.fehlt, w.mit_5m = {(IUSM, "2027-01-12"): berlin("2027-01-13", 1, 35)}, False
rc = w.abend(o, "2027-01-12")
ok("abend, ein Kurs fehlt noch: mit laengeren Pausen weiter, bis er da ist, dann Exit-Code 0",
   rc == 0 and w.pausen == [60, 120, 240, 480, 960, 1800, 1800, 1800] and alle_bis(o, "2027-01-12"), (rc, w.pausen))
zeilen = [z[11:19] + z[19:] for z in protokoll(o).splitlines() if "bis 2027-01-12 abgerechnet, Konto" in z]
ok("abend: die anderen vier Konten waren sofort fertig, nur das Geteilte hat gewartet",
   [z.split()[0] for z in zeilen] == ["23:35:00"] * 4 + ["01:36:00"] and "d_geteilt" in zeilen[-1] and "Xetra-Kerze 2027-01-12 fuer IUSM.DE noch nicht bei Yahoo" in protokoll(o)
   and "5-Minuten-Kerzen nicht geladen (RuntimeError: Yahoo liefert keine 5-Minuten-Kerzen)" in protokoll(o), zeilen)

w.fehlt = {(IUSM, "2027-01-13"): None}
rc = w.abend(o, "2027-01-13", minuten=60)
ok("abend, der Kurs kommt nie: genau nach --minuten ein letzter Versuch, Exit-Code 1", rc == 1 and w.pausen == [60, 120, 240, 480, 960, 1740]
   and w.jetzt == berlin("2027-01-14", 0, 35) and w.abrufe == 7, (rc, w.pausen, w.abrufe))
ok("abend: ein Satz sagt, was fehlt, und nur das", "Es fehlt noch: Geteiltes Konto" in protokoll(o).splitlines()[-1] and "IUSM.DE" in protokoll(o).splitlines()[-1]
   and "H1" not in protokoll(o).splitlines()[-1].replace("70 % H1 mit Bremse", "") and staende(o)["h1_bremse"] == "2027-01-13" and staende(o)["d_geteilt"] == "2027-01-12")
w.fehlt = {}
ok("abend, einen Tag spaeter: beide Tage werden nachgeholt", w.abend(o, "2027-01-14") == 0 and alle_bis(o, "2027-01-14")
   and [x[0] for x in konto(o)["verlauf"]] == ["2027-01-12", "2027-01-13", "2027-01-14"])
w.fehlt = {(NASDAQ, "2027-01-15"): None}
ok("abend --minuten 0: genau ein Versuch", w.abend(o, "2027-01-15", minuten=0) == 1 and w.abrufe == 1 and w.pausen == [])
echt_holen, w.holen = w.holen, lambda syms, start=None: 1 / 0
ok("abend, Yahoo antwortet gar nicht: Exit-Code 1, der Grund steht im Protokoll", w.abend(o, "2027-01-15", minuten=5) == 1 and w.pausen == [60, 120, 120]
   and "Abruf bei Yahoo gescheitert (ZeroDivisionError" in protokoll(o).splitlines()[-1], w.pausen)
w.holen, w.fehlt = echt_holen, {}

vorher = {p: p.read_bytes() for p in o.rglob("*.json")}
with ep._sperre(o / "abend.sperre") as frei:
    ok("abend: laeuft im selben Ordner schon einer, macht der zweite nichts und sagt es", frei and w.abend(o, "2027-01-15") == 0 and w.abrufe == 0
       and {p: p.read_bytes() for p in o.rglob("*.json")} == vorher and "laeuft schon ein Abendlauf" in protokoll(o).splitlines()[-1])
fremd = subprocess.Popen([sys.executable, "-c", "import sys, time; from pathlib import Path; from sim.etf_papier import _sperre\n"
                          "with _sperre(Path(sys.argv[1])) as frei: print(frei, flush=True); time.sleep(60)", str(o / "abend.sperre")],
                         cwd=WURZEL, stdout=subprocess.PIPE, text=True)
assert fremd.stdout.readline().strip() == "True"
gesperrt = (w.abend(o, "2027-01-15"), w.abrufe)
fremd.kill()                                                     # wie ein Absturz: Es kann nichts mehr aufgeraeumt werden
fremd.communicate()                                              # wartet, bis es wirklich weg ist
ok("abend: die Sperre gilt auch zwischen zwei Programmen und verschwindet mit einem Absturz von selbst", gesperrt == (0, 0)
   and w.abend(o, "2027-01-15") == 0 and alle_bis(o, "2027-01-15"), gesperrt)

hinweis = [w.abend(o, tag, stunde=14, minute=0) == 0 and w.abrufe == 0 and protokoll(o).splitlines()[-1].partition("abgerechnet.")[2] for tag in ("2027-01-16", "2027-01-18")]
ok("abend, zu frueh gestartet: am US-Feiertag 18.1. steht da, ab wann es geht, am Samstag nichts", hinweis == ["", " Der heutige Tag laesst sich ab 23:30 Uhr abrechnen."], hinweis)
hinweis = [ep._stand_text(ep.EtfPapier([], o), berlin(tag, 14, 0)) for tag in ("2026-12-24", "2026-12-25", "2026-12-31")]
ok("Derselbe Hinweis, wenn nur die US-Boerse offen ist: am 24.12. schliesst sie frueher, am 25.12. ist alles zu",
   hinweis == ["Der heutige Tag laesst sich ab 20:30 Uhr abrechnen.", "", "Der heutige Tag laesst sich ab 23:30 Uhr abrechnen."], hinweis)
ok("abend am US-Feiertag 18.1.: nur das Geteilte Konto hat einen Xetra-Tag abzurechnen", w.abend(o, "2027-01-18") == 0
   and staende(o) == {**dict.fromkeys(staende(o), "2027-01-15"), "d_geteilt": "2027-01-18"}, staende(o))

ok("abend verpasst und erst am naechsten Mittag gestartet: der Vortag wird nachgeholt, der laufende Tag bleibt offen",
   w.abend(o, "2027-01-20", stunde=12, minute=0) == 0 and alle_bis(o, "2027-01-19"), staende(o))

(o / "h1_bremse" / "orders.csv").unlink()
(o / "h1_bremse" / "orders.csv").mkdir()                         # laesst sich nicht schreiben, so wie eine Tabelle, die in Excel offen ist
rc = w.abend(o, "2027-01-20")
ok("Tabelle in Excel offen: das Konto wird trotzdem abgerechnet, das Protokoll sagt es", rc == 0 and alle_bis(o, "2027-01-20")
   and "h1_bremse: Tabelle nicht geschrieben" in protokoll(o))
(o / "h1_bremse" / "orders.csv").rmdir()
for name in ("konto.json", "konto.alt.json"):
    (o / "h1_nasdaq" / name).write_text("kaputt", encoding="utf-8")
rc = w.abend(o, "2027-01-21")
ok("abend, ein Konto unlesbar: die anderen laufen weiter, Exit-Code 1 und Meldung", rc == 1 and konto(o)["letzter_tag"] == "2027-01-21" and w.pausen == []
   and protokoll(o).splitlines()[-1].endswith("Es fehlt noch: H1 Nasdaq in Dritteln (konto.json und Reserve unlesbar)"), protokoll(o).splitlines()[-1])
ok("Die Tabelle ist danach wieder da und vollstaendig", len((o / "h1_bremse" / "orders.csv").read_text(encoding="utf-8").splitlines()) == 1 + len(konto(o, "h1_bremse")["orders"]))

o2 = ordner()
(o2 / "abend.log").mkdir()                                       # Protokoll laesst sich nicht schreiben
ok("abend: ein gesperrtes Protokoll haelt das Abrechnen nicht auf", w.abend(o2, "2027-01-11") == 0 and alle_bis(o2, "2027-01-11")
   and "abend.log nicht geschrieben" in w.schirm.getvalue())
echt_data, ep.DATA = ep.DATA, ordner() / "sim" / "data"
rc, neu_da = w.abend(None, "2027-01-11"), ep.DATA
ep.DATA = echt_data
ok("abend ohne --ordner: Die Konten liegen in sim/data, der Ordner wird bei Bedarf angelegt", rc == 0 and alle_bis(neu_da, "2027-01-11"))
echt_lauf, ep.EtfPapier.lauf = ep.EtfPapier.lauf, lambda self, jetzt: {}["Programmfehler"]
o3 = ordner()
rc = w.abend(o3, "2027-01-11")
ep.EtfPapier.lauf = echt_lauf
ok("abend: ein Programmfehler steht mit der Stelle im Code im Protokoll, Exit-Code 1", rc == 1 and "FEHLER, abgebrochen" in protokoll(o3) and "KeyError: 'Programmfehler'" in protokoll(o3))
davor = datetime.now(ep.BERLIN).replace(microsecond=0)
with contextlib.redirect_stdout(io.StringIO()):
    ep.abend(0, o3 / "echt", lambda *a: 1 / 0, lambda *a: 1 / 0)
ok("abend: Im Alltag gilt die echte Uhrzeit", davor <= datetime.fromisoformat(protokoll(o3 / "echt")[:19]).replace(tzinfo=ep.BERLIN) <= datetime.now(ep.BERLIN))

gerufen = []
echt_abend, ep.abend = ep.abend, lambda *a: gerufen.append(a) or 7
rc = ep.main(["etf_papier", "abend", "--minuten", "5", "--ordner", "X"]), ep.main(["etf_papier", "abend"])
ep.abend = echt_abend
ok("Befehl: --minuten und --ordner kommen an, der Exit-Code geht nach aussen", rc == (7, 7) and gerufen == [(5.0, Path("X")), (240, None)], gerufen)
echt = ep.backtest, ep.abgleich, ep.bericht_zeilen
ep.backtest, ep.abgleich, ep.bericht_zeilen = lambda ab: f"backtest {ab}", lambda wo: f"abgleich {wo}", lambda wo: [f"bericht {wo}"]
with contextlib.redirect_stdout(io.StringIO()) as schirm:
    rc = [ep.main(["etf_papier", *x.split()]) for x in ("backtest", "backtest --ab 2020-01-01", "abgleich --ordner X", "bericht --ordner X", "")]
ep.backtest, ep.abgleich, ep.bericht_zeilen = echt
ok("Die anderen Befehle: richtige Funktion, richtige Angaben, ohne Befehl kommt die Hilfe", rc == [0] * 5 and schirm.getvalue().splitlines()[:4]
   == ["backtest 2021-01-01", "backtest 2020-01-01", "abgleich X", "bericht X"] and schirm.getvalue().splitlines()[4].startswith("usage: python -m sim.etf_papier"), schirm.getvalue()[:300])
bericht = "\n".join(ep.bericht_zeilen(o))
ok("Bericht: eine Zeile je Taktik, auch wenn ein Konto unlesbar ist", zeilen_von(bericht) == JE_TAKTIK and bericht.count("konto.json unlesbar") == 1, bericht)
r = subprocess.run([sys.executable, "-m", "sim.etf_papier", "bericht", "--ordner", str(o)], cwd=WURZEL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   env={name: wert for name, wert in os.environ.items() if name != "PYTHONIOENCODING"})       # die Umlaute muessen auch ohne diese Einstellung stimmen
ok("Befehl `bericht` von aussen aufgerufen: dieselbe Tabelle", r.returncode == 0 and r.stdout.strip() == bericht, r.stdout[-300:] + r.stderr[-300:])
r = subprocess.run([sys.executable, "-m", "sim.etf_papier", "abends"], cwd=WURZEL, capture_output=True, text=True, encoding="utf-8")
ok("Unbekannter Befehl: Fehler statt stiller Erfolg", r.returncode == 2)


# ---------------------------------------------------------------- 7 Fuer die vier Taktiken mit einem ETF hat sich nichts geaendert
class AltesDepot(ep.Depot):
    """umschichten Wort fuer Wort aus Commit b5cf898, dem Stand vor dem Umbau auf mehrere ETFs."""

    def umschichten(self, tag, ziel, eroeffnung, grund):
        KOSTEN = ep.KOSTEN
        if any(z < 0 for z in ziel.values()) or sum(ziel.values()) > 1 + 1e-9:
            raise ValueError(f"Zielanteile ungueltig (nur Long, kein Hebel): {ziel}")
        gesamt = self.wert(eroeffnung)
        orders = []
        diff = {s: ziel.get(s, 0.0) * gesamt - self.stueck.get(s, 0.0) * eroeffnung[s]
                for s in set(ziel) | {s for s, n in self.stueck.items() if n}}
        for s, d in sorted(diff.items(), key=lambda x: x[1]):      # negativ (Verkauf) zuerst
            px, vorher = eroeffnung[s], self.anteil(s, eroeffnung)
            alles_raus = ziel.get(s, 0.0) == 0.0
            if d < 0 or (alles_raus and self.stueck.get(s)):
                n = self.stueck[s] if alles_raus else min(-d / px, self.stueck[s])
                erloes, kosten = n * px * (1 - KOSTEN), n * px * KOSTEN
                gewinn = erloes - n * self.einstand[s]
                self.bargeld += erloes
                self.stueck[s] = 0.0 if alles_raus else self.stueck[s] - n
                orders.append(dict(datum=tag, etf=s, seite="VERKAUF", stueck=n, kurs=px, betrag_eur=n * px,
                                   kosten_eur=kosten, anteil_vorher=vorher, anteil_nachher=self.anteil(s, eroeffnung),
                                   gewinn_eur=gewinn, grund=grund))
            elif d > 0:
                betrag = min(d, self.bargeld / (1 + KOSTEN))       # nie mehr ausgeben als da ist
                if betrag <= 0:
                    continue
                n, alt = betrag / px, self.stueck.get(s, 0.0)
                self.einstand[s] = (alt * self.einstand.get(s, 0.0) + betrag * (1 + KOSTEN)) / (alt + n)
                self.stueck[s] = alt + n
                self.bargeld -= betrag * (1 + KOSTEN)
                orders.append(dict(datum=tag, etf=s, seite="KAUF", stueck=n, kurs=px, betrag_eur=betrag,
                                   kosten_eur=betrag * KOSTEN, anteil_vorher=vorher,
                                   anteil_nachher=self.anteil(s, eroeffnung), gewinn_eur=None, grund=grund))
        return orders


def altes_konto(taktik, kerzen, ab, bis):
    """rechnen und tag_verarbeiten aus Commit b5cf898, ohne die Teile fuer den Papierhandel."""
    k = ep.Konto(taktik)
    k.depot = AltesDepot()
    tage = sorted(set(kerzen[NASDAQ].index) | set(kerzen[NASDAQ_ETF].index))
    vor = [d for d in tage if str(d.date()) < ab and d in kerzen[NASDAQ].index]
    signal = lambda bis_: taktik.ziel({s: kerzen[s]["close"].loc[:bis_] for s in taktik.signale})
    try:
        k.auftrag = dict(zip(("ziel", "grund"), signal(vor[-1]))) if vor else None
    except ZuWenigDaten:
        pass
    for tag in [d for d in tage if ab <= str(d.date()) <= bis]:
        t = str(tag.date())
        if tag in kerzen[NASDAQ_ETF].index:
            if k.auftrag is not None:
                auf = {s: float(kerzen[s].at[tag, "open"]) for s in taktik.etfs}
                ziel = k.auftrag["ziel"]
                if any(abs(ziel.get(s, 0.0) - k.depot.anteil(s, auf)) > taktik.schwelle
                       or (ziel.get(s, 0.0) == 0 and k.depot.stueck.get(s)) for s in taktik.etfs):
                    k.orders += k.depot.umschichten(t, ziel, auf, k.auftrag["grund"])
            for s in taktik.etfs:
                k.depot.kurs[s], k.depot.kurs_tag[s] = float(kerzen[s].at[tag, "close"]), t
            k.verlauf.append((t, k.depot.wert()))
        if tag in kerzen[NASDAQ].index:
            try:
                k.auftrag = dict(zip(("ziel", "grund"), signal(tag)))
            except ZuWenigDaten:
                k.auftrag = None
        k.letzter_tag = t
    return k


def genau_gleich(kerzen, ab, bis="2099-12-31"):
    """Jede Order mit allen Feldern, jeder Kontostand und das Depot am Ende: ohne jede Toleranz gleich. Rueckgabe: Zahl der Orders."""
    n = 0
    for taktik in EINZEL():
        neu, alt = ep.rechnen(taktik, kerzen, ab, bis), altes_konto(taktik, kerzen, ab, bis)
        assert [{**o, "nachgeholt": None} for o in neu.orders] == [{**o, "nachgeholt": None} for o in alt.orders], (taktik.key, ab)
        assert neu.verlauf == alt.verlauf and neu.depot.als_dict() == alt.depot.als_dict() and neu.auftrag["ziel"] == alt.auftrag["ziel"], (taktik.key, ab)
        n += len(neu.orders)
    return n


assert len(EINZEL()) == 4
anzahl = sum(genau_gleich({s: markt(saat)[0][s] for s in (NASDAQ, NASDAQ_ETF)}, "2025-06-01") for saat in range(11, 15))
ok("Die vier Taktiken mit einem ETF rechnen genau wie vor dem Umbau (Kunstkurse, ohne Toleranz)", anzahl > 300, anzahl)
DATEN = Path.home() / "trading212-daten"
archiv = Path(os.environ.get("KERZEN_DB") or DATEN / "kerzen.db")
if archiv.exists():
    con = sqlite3.connect(f"file:{archiv.as_posix()}?mode=ro", uri=True)
    echt = {}
    for s in (NASDAQ, NASDAQ_ETF):
        x = pd.read_sql("select ts, open, high, low, close, volume from kerzen where symbol=? and intervall='1d' order by ts", con, params=(s,))
        x.index = pd.to_datetime(x.pop("ts"), unit="s").dt.normalize()
        echt[s] = x.dropna(subset=["open", "close"]).loc[lambda y: ~y.index.duplicated(keep="last")]
    con.close()
    anzahl = genau_gleich(echt, "2000-01-01")
    ok(f"Dasselbe ueber das ganze Kerzen-Archiv: {anzahl} Orders, {len(echt[NASDAQ_ETF])} Tage je Taktik, alles genau gleich", anzahl > 500, anzahl)
else:
    print("--  ohne Kerzen-Archiv: Vergleich ueber echte Kurse ausgelassen")


# ---------------------------------------------------------------- 8 Backtest von D = Gegenrechnung
anzahl, bekommen = 0, 0.0
for saat in (1, 6, 7, 14):                                       # mit fehlenden Tagen, leeren und alten Eroeffnungen, Ausschuettungen
    kurse, _ = markt(saat, luecken_bis="2027-07-30")
    b = ep.rechnen(D, kurse, "2026-01-02", "2027-07-30")
    assert wie_gegenrechnung(b, kurse, "2026-01-02", "2027-07-30"), f"Markt {saat}"
    anzahl, bekommen = anzahl + len(b.orders), bekommen + sum(x[3] for x in b.ausschuettungen)
    assert {o["etf"] for o in b.orders} == set(D.etfs), f"Markt {saat}: nicht alle ETFs gehandelt"
ok("Backtest: vier Maerkte, jede Order und jeder Kontostand wie in der Gegenrechnung", anzahl > 250 and bekommen > 0.1, (anzahl, bekommen))
_, _, soll = gegenrechnung(kurse, "2026-01-02", "2027-07-30")
info, k = soll.attrs["info"], ep.Konto(D)
for tag in soll.index[soll.index >= T("2026-01-02")]:
    davor = max(x.index[x.index < tag][-1] for x in kurse.values())
    schluss = k.schlusskurse(kurse, davor)
    ziel = D.ziel(schluss)[0]
    assert max(abs(ziel.get(s, 0.0) - soll.at[tag, s]) for s in D.etfs) < 1e-12, (tag, ziel)
    if tag in info:                                              # am ersten Handelstag des Monats auch alle Staerken
        staerke = D.rotation(schluss)[1]
        assert list(staerke) == list(info[tag]["zugelassen"]) and all(nahe(x, info[tag]["zugelassen"][s], 1e-12) for s, x in staerke.items()), tag
ok("Das Ziel stimmt an jedem Handelstag, an jedem Monatsanfang auch jede einzelne Staerke", True)


# ---------------------------------------------------------------- 9 Papierhandel Abend fuer Abend
def abende(w, wohin, von, bis, taktiken=None, stoeren=None, uhrzeit=(23, 35), versuche=1):
    """Jeden Abend ein Lauf mit frisch gestartetem Programm: Alles Noetige muss auf der Platte stehen. Mit `versuche` am selben Abend auch
    mehrere Laeufe, jeweils nach der Pause. Rueckgabe: (Papierhandel, Meldungen)."""
    meld = []
    for tag in pd.date_range(von, bis):
        w.jetzt = berlin(tag.date(), *uhrzeit)
        if stoeren:
            stoeren(str(tag.date()))
        p = ep.EtfPapier(taktiken or [GeteiltesKonto()], wohin, meld.append, w.holen, w.holen_5m)
        for _ in range(versuche):
            p.lauf(w.jetzt)
            w.jetzt = max(w.jetzt, datetime.fromtimestamp(p.naechster_versuch, timezone.utc))
    return p, meld


KP, EXP = markt(108, luecken_bis="2026-10-15")               # hier haengt die Rotation in vier von sieben Monaten am letzten Kurs
w, o_papier = Welt(KP, EXP), ordner()
p, meld = abende(w, o_papier, "2026-12-30", "2027-07-16")
k = p.konten[0]
ok("Papier: erster Abend am 30.12., die Rotation gilt schon fuer Januar, gekauft wird am 4.1.",
   k.start == "2026-12-30" and "Rotation 01/2027" in k.orders[0]["grund"] and k.orders[0]["datum"] == "2027-01-04")
ok("Papier Abend fuer Abend = Gegenrechnung: jede Order, jeder Kontostand, auch ueber Silvester, Ostern, US-Feiertage und sieben Monatswechsel",
   wie_gegenrechnung(k, KP, "2027-01-04", "2027-07-16") and len(k.orders) > 20, len(k.orders))
ok("Papier: keine Stoerung gemeldet, keine Order nachgeholt, eine Ausschuettung im Depot gehabt", not any("FEHLER" in m for m in meld)
   and not any(o["nachgeholt"] for o in k.orders) and sum("Ausschuettung IUSM.DE am" in m for m in meld) == sum(x[3] > 0 for x in k.ausschuettungen) > 0)
ok("Papier: am US-Feiertag 31.5. wird abgerechnet, sonst kaeme der Kurs vom letzten Handelstag im Mai zu spaet fuer Juni",
   any(m.startswith("d_geteilt: bis 2027-05-31 abgerechnet") for m in meld) and [x[0] for x in k.verlauf] == [str(t.date()) for t in KP[SXR8].index if "2026-12-30" < str(t.date()) <= "2027-07-16"]
   and not any("keine Xetra-Kerze" in m for m in meld))
b = ep.rechnen(D, KP, "2026-12-31", "2027-07-16")
ok("Papier = Backtest mit demselben Code", [(o["datum"], o["etf"], o["seite"], o["grund"]) for o in b.orders] == [(o["datum"], o["etf"], o["seite"], o["grund"]) for o in k.orders]
   and all(nahe(x["stueck"], y["stueck"]) for x, y in zip(b.orders, k.orders)) and nahe(b.depot.wert(), k.depot.wert(), 1e-6))
with (o_papier / "d_geteilt" / "orders.csv").open(encoding="utf-8", newline="") as f1, (o_papier / "d_geteilt" / "equity.csv").open(encoding="utf-8", newline="") as f2:
    zeilen_o, zeilen_k = list(csv.DictReader(f1, delimiter=";")), list(csv.DictReader(f2))
ok("Tabellen fuer Excel: jede Order und jeder Kontostand steht drin", [(z["datum"], z["etf"], z["seite"], float(z["stueck"]), z["grund"]) for z in zeilen_o]
   == [(o["datum"], o["etf"], o["seite"], o["stueck"], o["grund"]) for o in k.orders] and [(z["zeit"], float(z["konto_eur"])) for z in zeilen_k] == [(t, round(v, 4)) for t, v in k.verlauf]
   and konto(o_papier)["konto_eur"] == round(k.depot.wert(), 2), (zeilen_o[:1], zeilen_k[:1]))


# ---------------------------------------------------------------- 10 Stoerungen
def ohne(kurse, *paare):
    """Dieselben Kurse, nur fehlen diese (ETF, Tag) ganz."""
    kurse = dict(kurse)
    for s, tag in paare:
        kurse[s] = kurse[s].drop(T(tag))
    return kurse


EXTAG_MAERZ = str(next(t.date() for t in EXP[IUSM] if t >= T("2027-03-01")))
LUECKEN = [(NASDAQ_ETF, "2027-01-12"), (SXR8, "2027-01-29"), (EXS1, "2027-02-10"), (GLD, "2027-02-10"), (GLD, "2027-02-26"), (XEON, "2027-02-03"),
           (IUSM, "2027-02-01"), (IUSM, EXTAG_MAERZ), *((s, "2027-01-21") for s in D.etfs)]
w, o_ersatz = Welt(KP, EXP), ordner()
w.fehlt, w.duenn = dict.fromkeys(LUECKEN), ("2027-02-01", EXTAG_MAERZ)
p, meld = abende(w, o_ersatz, "2026-12-30", "2027-06-04")
ok("Tageskerzen fehlen fuer immer, bei jedem der sechs ETFs: aus 5-Minuten-Kerzen gebaut, gleiche Orders, gleiches Konto",
   wie_gegenrechnung(p.konten[0], KP, "2027-01-04", "2027-06-04") and not any("FEHLER" in m for m in meld), [m for m in meld if "FEHLER" in m][:2])
ok("Fuer alle ETFs zusammen hoechstens ein Zusatzabruf je Luecke", w.abrufe_5m == len({tag for _, tag in LUECKEN}), w.abrufe_5m)
gemerkt = json.loads((o_ersatz / "ersatz.json").read_text(encoding="utf-8"))
ok("Die nachgebauten Kerzen stehen in ersatz.json, auch nach den 60 Tagen, die Yahoo sie liefert", {(s, tag) for s in gemerkt for tag in gemerkt[s]} == set(LUECKEN))
ok("Abgleich: Papier und Nachrechnung stimmen ueberein", ep.abgleich(o_ersatz, w.holen, w.holen_5m).startswith("OK       d_geteilt"), ep.abgleich(o_ersatz, w.holen, w.holen_5m))
stand = konto(o_ersatz)
stand["depot"]["bargeld"] += 3
(o_ersatz / "d_geteilt" / "konto.json").write_text(json.dumps(stand), encoding="utf-8")
ok("Abgleich: 3 EUR zu viel fallen auf", ep.abgleich(o_ersatz, w.holen, w.holen_5m).startswith("PRUEFEN  d_geteilt"))
for schrott in ("kaputt", "[]", '{"SXR8.DE": 5}'):
    (o_ersatz / "ersatz.json").write_text(schrott, encoding="utf-8")
    meld = []
    assert ep.EtfPapier([], o_ersatz, meld.append).ersatz == {} and "ersatz.json unlesbar" in meld[0], schrott
ok("ersatz.json kaputt: Meldung, dann wird neu geholt", True)

w, o = Welt(KP, EXP), ordner()                                   # ersatz.json laesst sich nicht schreiben: heute trotzdem rechnen
w.fehlt = {(SXR8, "2027-01-12"): None}
(o / "ersatz.json").mkdir()
p, meld = abende(w, o, "2027-01-11", "2027-01-12")
ok("ersatz.json nicht schreibbar: abgerechnet wird trotzdem", p.konten[0].letzter_tag == "2027-01-12" and any("ersatz.json nicht gespeichert" in m for m in meld), meld)

w, o = Welt(KP, EXP), ordner()                                   # Beim ersten Start fehlen zwei Kerzen aus den letzten Wochen, so wie es wirklich war
w.fehlt = {(NASDAQ_ETF, "2026-12-18"): None, (SXR8, "2026-12-21"): None}
abende(w, ordner(), "2026-12-30", "2026-12-30", [H1Bremse()])
abrufe_a = w.abrufe_5m
p, meld = abende(w, o, "2026-12-30", "2027-01-05")
ok("Luecken aus der Zeit vor dem Start: D rechnet damit und baut sie nach, Kandidat A braucht sie nicht", abrufe_a == 0
   and {(s, tag) for s, x in p.ersatz.items() for tag in x} == set(w.fehlt) and wie_gegenrechnung(p.konten[0], KP, "2027-01-04", "2027-01-05"), (abrufe_a, p.ersatz))
for taktik in H1Bremse(), GeteiltesKonto():                      # Beide kaufen am 25.3., am naechsten Handelstag ist der Kurs 5 % tiefer
    w, o = Welt(KP, EXP), ordner()
    w.fehlt = {(NASDAQ_ETF, "2027-03-25"): None}
    abende(w, o, "2027-03-24", "2027-04-01", [taktik])
    (o / "ersatz.json").unlink()
    text = ep.abgleich(o, w.holen, w.holen_5m)
    assert text.startswith(f"OK       {taktik.key}") and not (o / "ersatz.json").exists(), text
    w.mit_5m = False
    assert ep.abgleich(o, w.holen, w.holen_5m).startswith(f"PRUEFEN  {taktik.key}"), "Der fehlende Tag macht keinen Unterschied, also prueft das hier nichts"
ok("Abgleich: baut fehlende Kerzen seit dem Start selbst nach, schreibt aber nichts in den Ordner", True)
ok("Abgleich ohne ein gestartetes Konto sagt das", ep.abgleich(ordner()) == "Noch kein Papierkonto gestartet.")

# Ein Kurs fehlt, und 5-Minuten-Kerzen gibt es auch nicht
w, o = Welt(KP, EXP), ordner()
w.mit_5m, w.fehlt = False, {(XEON, tag): None for tag in ("2027-02-01", "2027-02-26", "2027-03-01", "2027-04-01")}
p, meld = abende(w, o, "2027-01-28", "2027-04-07")
ok("Geldmarkt-ETF ohne Kurs: haelt nichts auf, es gilt sein letzter", wie_gegenrechnung(p.konten[0], ohne(KP, *w.fehlt), "2027-01-29", "2027-04-07")
   and sum("XEON.DE: keine Xetra-Kerze" in m for m in meld) == 4 and not any("FEHLER" in m for m in meld))

w, o = Welt(KP, EXP), ordner()
w.mit_5m, w.fehlt = False, {(IUSM, "2027-01-29"): None, (EXS1, "2027-02-11"): None}


def morgens(tag):
    """Am Abend fehlt der Kurs, der Rechner versucht es am naechsten Morgen um 8:10 Uhr noch einmal."""
    gestern = str(date.fromisoformat(tag) - timedelta(days=1))
    if gestern in ("2027-01-29", "2027-02-11"):
        fertig = {k_.t.key: k_.letzter_tag for k_ in ep.EtfPapier(None, o, lambda m: None).konten if k_.start}
        wartet.append(fertig == {"h1_bremse": gestern, "d_geteilt": str(date.fromisoformat(gestern) - timedelta(days=1))})
        w.jetzt = berlin(tag, 8, 10)
        ep.EtfPapier([H1Bremse(), GeteiltesKonto()], o, lambda m: None, w.holen, w.holen_5m).lauf(w.jetzt)
        w.jetzt = berlin(tag)


wartet = []
p, meld = abende(w, o, "2027-01-21", "2027-03-05", [H1Bremse(), GeteiltesKonto()], morgens)
ok("Ein ETF von D fehlt: Kandidat A ist sofort fertig, D wartet bis zum Morgen", wartet == [True, True] and sum("noch nicht bei Yahoo" in m for m in meld) == 2, (wartet, meld[-1]))
ok("Kommt der Kurs nie, ist der Tag fuer D kein Handelstag, auch der letzte im Monat: wie in der Gegenrechnung ohne diese Kurse",
   wie_gegenrechnung(p.konten[1], ohne(KP, *w.fehlt), "2027-01-22", "2027-03-05") and not any(o_["nachgeholt"] for o_ in p.konten[1].orders)
   and not any("nicht gehandelt" in m for m in meld))            # das stand schon morgens im Protokoll, abends nicht noch einmal
for an, aus, wieder in ("2026-12-30", "2027-01-04", "2027-01-05"), ("2027-01-11", "2027-01-12", "2027-01-13"):       # Rechner aus, und auch spaeter kein Kurs
    w, o = Welt(KP, EXP), ordner()
    w.mit_5m, w.fehlt = False, {(IUSM, aus): None, (XEON, aus): None}
    meld = [m for tag in (an, wieder) for m in abende(w, o, tag, tag, [H1Bremse(), GeteiltesKonto()], versuche=5)[1]]
    assert [x[0] for x in konto(o)["verlauf"]] == [wieder], konto(o)["verlauf"]
    assert [m for m in meld if "nicht gehandelt" in m] == [f"d_geteilt: IUSM.DE: auch spaeter keine Xetra-Kerze fuer {aus}, an diesem Tag wurde nicht gehandelt"], meld
ok("Ein Tag faellt fuer D ganz aus: Das steht genau einmal im Protokoll, Feiertage und Wochenenden dagegen nicht", True)
ganz_weg = Welt({s: x for s, x in KP.items() if s != IUSM}, EXP)
ganz_weg.holen = lambda syms, start=None, echt=ganz_weg.holen: echt([s for s in syms if s in ganz_weg.k])
p, meld = abende(ganz_weg, ordner(), "2027-01-11", "2027-01-12", TAKTIKEN())
ok("Yahoo kennt einen ETF gar nicht: nur D wartet und sagt, worauf", [k_.letzter_tag for k_ in p.konten] == ["2027-01-12", "2027-01-12", "", "2027-01-12", "2027-01-12"]
   and p.gruende == {"d_geteilt": "keine Kurse fuer IUSM.DE"}, p.gruende)

# Freitag, 12.2. verpasst, am Montag ist US-Feiertag und nur Xetra offen
for fehlt, fertig in ({}, ["2027-02-12", "2027-02-15"]), ({(NASDAQ, "2027-02-12"): None}, ["2027-02-11", "2027-02-11"]):
    w, o = Welt(KP, EXP), ordner()
    w.mit_5m, w.fehlt = False, fehlt
    p, meld = [abende(w, o, tag, tag, [H1Bremse(), GeteiltesKonto()]) for tag in ("2027-02-11", "2027-02-15")][1]
    assert [k_.letzter_tag for k_ in p.konten] == fertig, (fehlt, meld)
ok("Am US-Feiertag zwei Tage nachholen: beide Konten in einem Lauf fertig, aber nicht, solange der Nasdaq-Kurs vom Freitag fehlt", True)
w, o, bis_ = Welt(KP, EXP), ordner(), []
w.mit_5m, w.fehlt = False, {(s, "2027-02-15"): None for s in D.etfs}
for tag, *um in ("2027-02-12", 23, 35), ("2027-02-15", 23, 35), ("2027-02-16", 7, 55), ("2027-02-16", 8, 5):
    p, meld = abende(w, o, tag, tag, uhrzeit=um)
    bis_.append(p.konten[0].letzter_tag)
ok("Vom US-Feiertag kommt gar kein Kurs: D wartet bis 8 Uhr am naechsten Morgen, dann geht es ohne diesen Tag weiter", bis_ == ["2027-02-12"] * 3 + ["2027-02-15"]
   and sum("der Auftrag gilt am naechsten Handelstag" in m for m in meld) == 5, (bis_, meld))

# Rechner zwei Wochen aus, ueber den Monatswechsel. Danach mittags an: Der laufende Tag ist noch nicht fertig
w, o = Welt(KP, EXP), ordner()
abende(w, o, "2027-01-21", "2027-01-27")
abende(w, o, "2027-02-09", "2027-02-09", uhrzeit=(12, 0))
p, meld = abende(w, o, "2027-02-09", "2027-03-05")
nach = {bool(o_["nachgeholt"]) for o_ in p.konten[0].orders if "2027-01-28" < o_["datum"] <= "2027-02-09"}
ok("Zwei Wochen aus, auch ueber den Monatswechsel: gleiche Orders, die spaeten sind als nachgeholt markiert", wie_gegenrechnung(p.konten[0], KP, "2027-01-22", "2027-03-05")
   and nach == {True} and not any(o_["nachgeholt"] for o_ in p.konten[0].orders if not "2027-01-28" < o_["datum"] <= "2027-02-09"))
faellt = KP[NASDAQ_ETF].assign(**{sp: 100 * 0.97 ** np.arange(len(KP[NASDAQ_ETF])) for sp in ("open", "high", "low", "close", "wert")})
w, o = Welt({NASDAQ: KP[NASDAQ], NASDAQ_ETF: faellt}, {}), ordner()
p, meld = [abende(w, o, tag, tag, [Halten()]) for tag in ("2027-01-21", "2027-02-09")][1]
ok("Zwei Wochen aus, und der Kurs faellt in der Zeit jeden Tag um 3 %: kein Fehlalarm", p.konten[0].letzter_tag == "2027-02-09" and p.gruende == {}, meld)
p = ep.EtfPapier([H1Bremse()], ordner(), lambda m: None, lambda *a: 1 / 0)
gestoert = p.lauf(w.jetzt), p.pause
p.holen, w.jetzt = Welt(KP, EXP, w.jetzt).holen, w.jetzt + timedelta(minutes=2)
ok("Dauerlauf: Nach einer Stoerung ist die naechste Pause laenger, nach einem Erfolg wieder eine Minute", gestoert == (False, 120.0)
   and p.lauf(w.jetzt) and (p.pause, p.naechster_versuch) == (60.0, 0.0), (gestoert, p.pause))


# Split: Yahoo teilt alle alten Kurse von SXR8 durch 10. Die nachgebaute Kerze vom 12.1. steht noch mit dem alten Kurs in ersatz.json
def split_ab(s, x):
    return x.assign(**{sp: x[sp] / 10 for sp in ("open", "high", "low", "close", "wert")}) if s == SXR8 and w.jetzt >= berlin("2027-01-20") else x


w, o_vor = Welt(KP, EXP), ordner()
w.fehlt, w.umbau = {(SXR8, "2027-01-12"): None}, split_ab
vor_split = abende(w, o_vor, "2026-12-30", "2027-01-19")[0].konten[0].depot
p, meld = abende(w, o_vor, "2027-01-20", "2027-02-26")
ok("Split bei einem ETF von D: Stueckzahl mal 10, die gemerkte Kerze stoert nicht, jeder Abend wird abgerechnet",
   vor_split.stueck[SXR8] > 0 and any("SXR8.DE: Split erkannt (Faktor 10)" in m for m in meld) and not any("FEHLER" in m for m in meld)
   and sum("abgerechnet, Konto" in m for m in meld) == len([t for t in pd.bdate_range("2027-01-20", "2027-02-26") if eine_offen(t.date())]), [m for m in meld if "FEHLER" in m][:2])

# Ein falscher alter Kurs wuerde die Rotation verdrehen: an diesem Abend nicht rechnen
for s, zurueck, faellt_auf in ((EXS1, 210, 1), (EXS1, 240, 0), (GLD, 3, 1), (NASDAQ, 10, 1), (XEON, 60, 1)):
    def ein_abend_falsch(etf, x):
        if etf == s and w.jetzt == berlin("2027-01-28"):
            x.iloc[-zurueck, [x.columns.get_loc("close"), x.columns.get_loc("wert")]] *= 0.01
        return x

    w = Welt(KP, EXP)
    w.umbau = ein_abend_falsch
    p, meld = abende(w, ordner(), "2027-01-25", "2027-02-03")
    assert sum(f"{s}: Schlusskurs" in m and "passt nicht zum Vortag" in m for m in meld) == faellt_auf and wie_gegenrechnung(p.konten[0], KP, "2027-01-26", "2027-02-03"), (s, meld[-1])
ok("Ein falscher Schlusskurs, auch 210 Handelstage zurueck: an dem Abend nicht abgerechnet, am naechsten richtig. Noch aeltere braucht D nicht", True)
for tag in "2027-01-04", "2027-01-05":                           # der erste und der zweite Handelstag nach dem Start
    w = Welt(KP, EXP)
    w.umbau = lambda s, x: x.assign(open=np.where(x.index == T(tag), x["open"] * 10, x["open"])) if s == EXS1 and w.jetzt == berlin(tag) else x
    p, meld = abende(w, ordner(), "2026-12-30", "2027-01-08")
    assert wie_gegenrechnung(p.konten[0], KP, "2027-01-04", "2027-01-08") and [m.partition(" von ")[0] for m in meld if "FEHLER" in m] \
        == [f"FEHLER d_geteilt: EXS1.DE springt am {tag}"], (tag, [m for m in meld if "FEHLER" in m])
ok("Eine falsche Eroeffnung: an dem Abend nicht abgerechnet, am naechsten richtig", True)
KN = {s: x.assign(open=x["open"].where(x.index != T("2027-01-04"), 0.0)) if s != NASDAQ else x for s, x in KP.items()}
p, meld = abende(Welt(KN, EXP), ordner(), "2026-12-30", "2027-01-08", [H1Bremse(), GeteiltesKonto()])
ok("Gar keine Eroeffnung (0) am 4.1.: D kauft nach Regel 9 zum Schluss, Kandidat A rechnet nicht mit der 0, sondern meldet sie", wie_gegenrechnung(p.konten[1], KN, "2027-01-04", "2027-01-08")
   and p.konten[1].orders[0]["kurs"] == KN[p.konten[1].orders[0]["etf"]].at[T("2027-01-04"), "close"] and p.konten[0].orders == []
   and "SXRV.DE springt am 2027-01-04" in p.gruende["h1_bremse"], p.gruende)
w = Welt(KP, EXP)
w.umbau = lambda s, x: x.assign(close=np.where(x.index < T("2026-09-01"), x["close"] * 0.01, x["close"])) if s == GLD and w.jetzt == berlin("2027-01-11") else x
p, meld = abende(w, ordner(), "2027-01-11", "2027-01-12")
ok("Falsche Kurse beim ersten Start: Das Konto startet erst am naechsten Abend", p.konten[0].start == "2027-01-12" and "passt nicht zum Vortag" in meld[0], meld[:1])
w = Welt(KP, EXP)
w.umbau = lambda s, x: x.assign(wert=np.where(x.index < T("2027-01-13"), x["wert"] * 0.85, x["wert"])) if s == IUSM and w.jetzt == berlin("2027-01-13") else x
p, meld = abende(w, ordner(), "2027-01-11", "2027-01-13")
ok("Eine Ausschuettung von 18 % ist unglaubwuerdig: nicht abgerechnet", p.konten[0].letzter_tag == "2027-01-12" and "Ausschuettung von 18%" in meld[-1], meld[-1])
w = Welt(KP, EXP)
w.umbau = lambda s, x: x.assign(wert=np.where(x.index < T("2026-06-01"), x["wert"] * 0.85, x["wert"])) if s == NASDAQ_ETF and w.jetzt > berlin("2027-01-11") else x
p, meld = abende(w, ordner(), "2027-01-11", "2027-01-13", [H1Bremse()])
ok("Dasselbe lange vor dem Start haelt Kandidat A nicht auf, er rechnet nicht damit", p.konten[0].letzter_tag == "2027-01-13", meld[-1])
w, o = Welt(KP, EXP), ordner()                                   # An zwei Abenden fehlt in der alten Historie jeder dritte Tag, bei jedem ETF ein anderer
w.umbau = lambda s, x: x[(x.index > T("2026-11-01")) | (np.arange(len(x)) % 3 != D.etfs.index(s) % 3)] if s != NASDAQ and w.jetzt in (berlin("2027-01-12"), berlin("2027-01-29")) else x
p, meld = abende(w, o, "2027-01-11", "2027-01-29")
ok("Zu wenige gemeinsame Handelstage am Monatsletzten: kein Ziel, also auch keine Order am naechsten Tag", p.konten[0].auftrag is None and "Ziel keins (zu wenig Daten)" in meld[-1], meld[-1])
ok("Mitten im Monat macht das nichts, die Rotation steht schon fest", sum("Ziel keins" in m for m in meld) == 1 and len([o_ for o_ in p.konten[0].orders if o_["datum"] == "2027-01-12"]) == 2)
p, meld = abende(w, o, "2027-01-30", "2027-02-02")
ok("Am naechsten Abend sind die Kurse wieder da: Es geht mit dem richtigen Ziel weiter", p.konten[0].gemerkt["monat"] == "2027-02-01" and "2027-02-02" in {o_["datum"] for o_ in p.konten[0].orders}
   and "2027-02-01" not in {o_["datum"] for o_ in p.konten[0].orders}, p.konten[0].orders)


# ---- Funde der Pruefung vom 2026-12-30. Jeder dieser Faelle lief vorher leise falsch oder blieb haengen
def befehl(w, wohin, von, bis, aus=()):
    """Jeden Abend der echte Befehl `abend` mit allen Konten, nur nicht an den Tagen in `aus` (Rechner aus). Rueckgabe: {Tag: (Exit-Code, Pausen)}."""
    return {str(t.date()): (w.abend(wohin, t.date()), w.pausen) for t in pd.date_range(von, bis) if str(t.date()) not in aus}


def geld_und_orders(wohin):
    """Was am Ende zaehlt, fuer alle fuenf Konten: Orders (ohne „nachgeholt“), Kontostaende und Stueckzahlen."""
    return {t.key: ([{**o_, "nachgeholt": ""} for o_ in konto(wohin, t.key)["orders"]], konto(wohin, t.key)["verlauf"], konto(wohin, t.key)["depot"]["stueck"]) for t in TAKTIKEN()}


# Am 3.3. handeln A und D. An dem Abend ist der Rechner aus, und Yahoo hat fuer den Tag keine Kerze von SXRV
w, o = Welt(KP, EXP), ordner()
befehl(w, o, "2027-02-24", "2027-03-09")
RICHTIG = geld_und_orders(o)
assert {"2027-03-03"} == {o_["datum"] for o_ in RICHTIG["h1_bremse"][0]} and "2027-03-03" in {o_["datum"] for o_ in RICHTIG["d_geteilt"][0]}
for ohne_5m in (), (NASDAQ_ETF,):                                # der Abruf der 5-Minuten-Kerzen scheitert ganz, oder nur dieser ETF fehlt in der Antwort
    w, o = Welt(KP, EXP), ordner()
    w.fehlt, w.ab_5m, w.ohne_5m = {(NASDAQ_ETF, "2027-03-03"): None}, berlin("2027-03-04", 23, 38), ohne_5m
    rc = befehl(w, o, "2027-02-24", "2027-03-09", aus=("2027-03-03",))
    assert rc["2027-03-04"] == (0, [60, 120]) and not any(pausen for tag, (_, pausen) in rc.items() if tag != "2027-03-04"), rc
    assert geld_und_orders(o) == RICHTIG, ohne_5m
    grund = "der Abruf der 5-Minuten-Kerzen ist gescheitert" if not ohne_5m else "auch 5-Minuten-Kerzen kamen keine"
    gruppe = f"FEHLER {', '.join(t.key for t in TAKTIKEN())}: SXRV.DE: Bei Yahoo fehlt die Tageskerze 2027-03-03, {grund} | "
    assert protokoll(o).count(gruppe) == 2, protokoll(o)[-3000:]
ok("Rechner aus, Kerze fehlt, und die 5-Minuten-Kerzen kommen erst beim dritten Versuch: gewartet und danach gerechnet wie ohne Stoerung", True)
ok("Haben alle Konten denselben Grund, steht er nur einmal da, ohne technischen Fehlernamen", "RuntimeError: SXRV.DE" not in protokoll(o))
w, o = Welt(KP, EXP), ordner()
w.fehlt, w.mit_5m = {(NASDAQ_ETF, "2027-03-03"): None}, False
rc = befehl(w, o, "2027-02-24", "2027-03-05", aus=("2027-03-03",))
ok("Kommen sie nie: nach fuenf Versuchen in einer Viertelstunde wird ohne die Kerze gerechnet, das steht je Konto im Protokoll, am Abend danach ist Ruhe",
   rc["2027-03-04"] == (0, [60, 120, 240, 480]) and rc["2027-03-05"] == (0, []) and alle_bis(o, "2027-03-05")
   and protokoll(o).count("Nach 5 Versuchen wird ohne sie gerechnet") == 5 and protokoll(o).count("an diesem Tag wurde nicht gehandelt") == 5, (rc, protokoll(o)[-2500:]))
w, o = Welt(KP, EXP), ordner()                                   # erster Start, aber eine Kerze von vor drei Wochen fehlt: D braucht sie fuer die Rotation
w.fehlt, w.ab_5m = {(EXS1, "2027-02-10"): None}, berlin("2027-03-01", 23, 36)
rc = befehl(w, o, "2027-03-01", "2027-03-01")
ok("Beim ersten Start fehlt eine aeltere Kerze: nur D wartet, bis sie nachgebaut ist", rc == {"2027-03-01": (0, [60])}
   and [z.split()[2] for z in protokoll(o).splitlines() if "gestartet mit" in z] == ["h1_bremse:", "h1_bremse_50:", "h1_nasdaq:", "halten_nasdaq:", "d_geteilt:"], protokoll(o))
p = ep.EtfPapier([H1Bremse()], ordner(), lambda m: None)
p.konten[0].letzter_tag, p.ohne_5m = "2027-03-02", {NASDAQ_ETF: "Test"}
luecke = lambda: p._kerzen(p.konten[0], ohne(KP, (NASDAQ_ETF, "2027-03-03")), date(2027, 3, 4), berlin("2027-03-04"))
gewartet = []
for runde in "erste", "zweite":
    for versuch in range(1, 6):
        try:
            gewartet.append((runde, versuch, len(luecke())))
        except RuntimeError:
            pass
    p._kerzen(p.konten[0], KP, date(2027, 3, 4), berlin("2027-03-04"))        # die Kerze ist da: Der Zaehler faengt wieder von vorn an
ok("Der Zaehler gilt nur fuer Versuche hintereinander, bei denen eine Kerze fehlte", gewartet == [("erste", 5, 2), ("zweite", 5, 2)], gewartet)

# Am 9.6. abends ist der Rechner aus. Aus dem Nasdaq-Schluss dieses Tages folgen die Orders vom 10.6.
w, o = Welt(KP, EXP), ordner()
befehl(w, o, "2027-06-07", "2027-06-16")
RICHTIG = geld_und_orders(o)
assert "2027-06-10" in {o_["datum"] for o_ in RICHTIG["h1_bremse"][0]} & {o_["datum"] for o_ in RICHTIG["d_geteilt"][0]}
for ab, pausen, gleich in ((berlin("2027-06-10", 23, 37), [60, 120], True), (berlin("2027-06-11", 12, 0), [60, 120, 240, 480], False)):
    w, o = Welt(KP, EXP), ordner()
    w.fehlt = {(NASDAQ, "2027-06-09"): ab}
    rc = befehl(w, o, "2027-06-07", "2027-06-16", aus=("2027-06-09",))
    assert rc["2027-06-10"] == (0, pausen) and (geld_und_orders(o) == RICHTIG) == gleich and not any(ps for tag, (_, ps) in rc.items() if tag != "2027-06-10"), (ab, rc)
    assert ("^NDX: Bei Yahoo fehlt die Tageskerze 2027-06-09, damit auch das Ziel fuer den Handelstag danach. Nach 5 Versuchen" in protokoll(o)) == (not gleich), protokoll(o)[-1500:]
ok("Rechner aus, und fuer den Tag fehlt der Nasdaq-Schluss: warten, nach fuenf Versuchen ohne ihn rechnen und es sagen", True)

# Letzter Handelstag im Februar: Die nachgebaute Kerze ist so weit daneben, dass die Rotation kippt. Am naechsten Abend hat Yahoo die richtige
w, o = Welt(KP, EXP), ordner()
w.fehlt = {(NASDAQ_ETF, "2027-02-26"): berlin("2027-02-27", 12, 0)}
w.umbau_5m = lambda s, x: x.assign(close=x["close"] * np.where(x.index.tz_convert("Europe/Berlin").strftime("%Y-%m-%d %H") == "2027-02-26 17", 0.91, 1.0)) if s == NASDAQ_ETF else x
p, meld = abende(w, o, "2027-02-24", "2027-03-05")
k = p.konten[0]
rotation = {o_["grund"].partition("Rotation ")[2] for o_ in k.orders if o_["datum"] >= "2027-03-01"} | {k.auftrag["grund"].partition("Rotation ")[2]}
assert D.rotation(k.schlusskurse(KP, T("2027-03-02")))[0] == {IUSM: 0.15, NASDAQ_ETF: 0.15}, "Die echte Kerze macht keinen Unterschied, also prueft das hier nichts"
ok("Die Rotation entscheidet einmal im Monat: Eine spaetere Korrektur von Yahoo tauscht nicht mitten im Monat um", k.gemerkt["monat"] == "2027-03-01"
   and k.gemerkt["plaetze"] == {IUSM: 0.15} and k.gemerkt == konto(o)["gemerkt"] and len(rotation) == 1 and "2027-03-02" not in {o_["datum"] for o_ in k.orders}, (k.gemerkt, rotation))
w, o = Welt(KP, EXP), ordner()                                   # Mitten im Maerz fehlt diese Kerze an einem einzigen Abend, und 5-Minuten-Kerzen gibt es da auch nicht


def ein_abend_ohne(tag):
    w.mit_5m, w.fehlt = tag != "2027-03-10", {(NASDAQ_ETF, "2027-02-26"): None} if tag == "2027-03-10" else {}


p, meld = abende(w, o, "2027-02-24", "2027-03-19", stoeren=ein_abend_ohne)
schluss = p.konten[0].schlusskurse(ohne(KP, (NASDAQ_ETF, "2027-02-26")), T("2027-03-10"))
assert D.rotation(schluss)[0] == {IUSM: 0.15}, "Die Kerze macht keinen Unterschied, also prueft das hier nichts"
ok("Die entscheidende Kerze verschwindet spaeter fuer einen Abend: kein Tausch hin und zurueck", wie_gegenrechnung(p.konten[0], KP, "2027-02-25", "2027-03-19")
   and not any("FEHLER" in m for m in meld), meld[-1])
w, o, gemerkt = Welt(KP, EXP), ordner(), {}                      # Der Monatsletzte fehlt zuerst ganz und kommt erst am 3.3. nach
w.mit_5m, w.fehlt = False, {(IUSM, "2027-02-26"): berlin("2027-03-03", 12, 0)}
for tag, *um in ("2027-02-25", 23, 35), ("2027-02-27", 8, 10), ("2027-03-01", 23, 35), ("2027-03-02", 23, 35), ("2027-03-03", 23, 35), ("2027-03-04", 23, 35):
    p, meld = abende(w, o, tag, tag, uhrzeit=um)
    gemerkt[tag] = p.konten[0].gemerkt.get("monat"), sorted(p.konten[0].gemerkt.get("plaetze", {}))
ok("Fehlt der entscheidende Kurs, wird vorlaeufig gerechnet und erst festgehalten, wenn er da ist", [x[0] for x in gemerkt.values()] == ["2027-02-01"] * 4 + ["2027-03-01"] * 2
   and gemerkt["2027-03-04"][1] == [IUSM, NASDAQ_ETF] and p.konten[0].letzter_tag == "2027-03-04", gemerkt)

# „Adj Close“ (Spalte `wert`) stimmt an zwei Abenden nicht: am 7.6. (Start, die Rotation wird entschieden) die alten Werte, am 10.6. nur der letzte
def falscher_wert(s, x):
    if s in (NASDAQ_ETF, SXR8, EXS1, GLD) and w.jetzt in (berlin("2027-06-07"), berlin("2027-06-10")):
        return x.assign(wert=x["wert"] * np.where(x.index < T("2027-05-20") if w.jetzt == berlin("2027-06-07") else x.index == x.index[-1], 1.01 if s != GLD else 1.4, 1.0))
    return x


w, o = Welt(KP, EXP), ordner()
w.umbau = falscher_wert
befehl(w, o, "2027-06-07", "2027-06-16")
ok("Falscher „Adj Close“ bei ETFs, die nichts ausschuetten: keine Buchung, alle fuenf Konten wie ohne Stoerung", geld_und_orders(o) == RICHTIG and konto(o, "h1_bremse")["ausschuettungen"] == [])
genau = iusm(EXTAG)
ungenau = lambda tag: {s: x.assign(wert=np.where(x.index == x.index[-1], x["wert"] * 1.0005, x["wert"])) if s == IUSM and tag == T("2027-02-09") else x for s, x in genau(tag).items()}
k = abend_fuer_abend(Fest(halb), ungenau)
ok("IUSM: 0,05 % daneben am Abend davor ist keine Ausschuettung, die echte zaehlt", [x[1] for x in k.ausschuettungen] == ["2027-02-10"] and nahe(k.depot.stueck[IUSM], 5.1))

# Speichern und Laden
w, o = Welt(KP, EXP), ordner()
befehl(w, o, "2027-06-07", "2027-06-10")
(o / "d_geteilt" / "konto.json").unlink()
rc = befehl(w, o, "2027-06-11", "2027-06-16")
ok("konto.json ist weg, die Reserve ist noch da: Es geht mit ihr weiter statt mit neuen 1.000 EUR", geld_und_orders(o) == RICHTIG and konto(o)["start"] == "2027-06-07"
   and all(x == (0, []) for x in rc.values()) and "FEHLER d_geteilt: konto.json fehlt (FileNotFoundError). Weiter mit der Reserve, Stand 2027-06-09" in protokoll(o), protokoll(o)[-1500:])
w, o = Welt(KP, EXP), ordner()
befehl(w, o, "2027-06-07", "2027-06-10")
echt_replace = os.replace


def gesperrt(von, nach):
    if "d_geteilt" in str(nach):
        raise PermissionError(13, "Zugriff verweigert")
    echt_replace(von, nach)


os.replace = gesperrt
vorher = (o / "d_geteilt" / "konto.json").read_bytes()
rc = w.abend(o, "2027-06-11", minuten=0)
nachher = (o / "d_geteilt" / "konto.json").read_bytes()
(o / "d_geteilt" / "konto.json").write_bytes(b"")                # wie nach einem Stromausfall, und noch einmal laesst sie sich nicht schreiben
rc2 = w.abend(o, "2027-06-11", minuten=0)
os.replace = echt_replace
ok("Speichern gescheitert: Die alte Datei ist unversehrt, und eine leere wird nie zur Reserve", (rc, rc2) == (1, 1) and vorher == nachher
   and all(x == (0, []) for x in befehl(w, o, "2027-06-11", "2027-06-16").values()) and geld_und_orders(o) == RICHTIG, (rc, rc2))
alt = pd.DataFrame(dict(open=[100.0, 100.0 * (1 + 1e-12)], close=[100.0, 104.0]), index=pd.DatetimeIndex(["2027-01-11", "2027-01-12"]))
ok("Regel 9: Eine eingesetzte Eroeffnung wird auch erkannt, wenn sie in der zwoelften Stelle vom Vortagesschluss abweicht", ep.Konto(D)._handelskurs(alt, T("2027-01-12")) == 104.0
   and ep.Konto(D)._handelskurs(alt.assign(open=[100.0, 100.001]), T("2027-01-12")) == 100.001 and ep.Konto(H1Bremse())._handelskurs(alt, T("2027-01-12")) != 104.0)

# Split genau am Tag nach einer nachgebauten Kerze: Ihr alter Kurs passt nicht mehr, und an ihm haengt die Stueckzahl
for taktik, s_split in (GeteiltesKonto(), SXR8), (Halten(), NASDAQ_ETF):
    w = Welt(KP, EXP)
    zehnfach = lambda s, x: x.assign(**{sp: x[sp] / 10 for sp in x.columns if sp != "volume"}) if s == s_split and w.jetzt >= berlin("2027-01-20") else x
    w.fehlt, w.umbau, w.umbau_5m = {(s_split, "2027-01-19"): None}, zehnfach, zehnfach
    p, meld = abende(w, ordner(), "2026-12-30", "2027-02-05", [taktik])
    ohne_split = abende(Welt(KP, EXP), ordner(), "2026-12-30", "2027-02-05", [taktik])[0].konten[0]
    assert sum(f"{s_split}: Split erkannt (Faktor 10)" in m for m in meld) == 1 and not any("FEHLER" in m for m in meld), (taktik.key, [m for m in meld if "FEHLER" in m][:2])
    assert nahe(p.konten[0].depot.wert(), ohne_split.depot.wert(), 1e-6), taktik.key
ok("Split am Tag nach einer nachgebauten Kerze: Sie wird neu gebaut, die Stueckzahl umgerechnet, das Konto stimmt (D und Halten)", True)


# ---------------------------------------------------------------- 11 Bericht, Backtest, Pruefpunkte
bericht = "\n".join(ep.bericht_zeilen(o_papier))
zeile = next(z for z in bericht.splitlines() if D.titel in z and z.startswith("|"))
letztes = konto(o_papier)
ok("Bericht: D mit Konto, Zahl der Orders, Ziel je ETF und Rotation, die anderen noch nicht gestartet", f"| {len(letztes['orders'])} |" in zeile
   and all(f"{s} {z:.0%}" in zeile for s, z in letztes["auftrag"]["ziel"].items()) and "Rotation 07/2027" in zeile and bericht.count("noch nicht gestartet") == 4
   and zeilen_von(bericht) == JE_TAKTIK, bericht)
ok("Bericht: 5 Punkte bei D und beim halben Einsatz, 10 bei den anderen", "10 Punkte bei „H1 mit Schwankungs-Bremse“, „H1 Nasdaq in Dritteln“, „Vergleich: Nasdaq-ETF halten“; 5 Punkte bei "
   "„H1 mit Schwankungs-Bremse, Einsatz 50%“, „Geteiltes Konto: 70 % H1 mit Bremse, 30 % Rotation“ (je ETF)." in bericht.splitlines()[-1], bericht.splitlines()[-1])
ok("Messlatte im Bericht ist die letzte Zeile: einfach halten", TAKTIKEN()[-1].key == "halten_nasdaq")

mini = ordner() / "kerzen.db"                                    # Archiv mit Nasdaq, SXRV und IUSM. IUSM hat dort keine Spalte `wert`
con = sqlite3.connect(mini)
con.execute("create table kerzen(symbol, intervall, ts, open, high, low, close, volume)")
con.execute("create table dividenden(symbol, tag, betrag)")
con.execute("insert into dividenden values ('IUSM.DE', 0, 1.0)")
for s in (NASDAQ, NASDAQ_ETF, IUSM):
    con.executemany("insert into kerzen values (?, '1d', ?, ?, ?, ?, ?, ?)",
                    [(s, int(t.timestamp()) + 7200, r.open, r.high, r.low, r.close, r.volume) for t, r in K[s].iterrows()])
con.execute("insert into kerzen values (?, '1d', ?, null, null, null, null, 0)", (NASDAQ_ETF, int(T("2026-07-04").timestamp())))      # leere Zeile an einem Samstag
con.commit()
con.close()
umgebung, geholt = os.environ.get("KERZEN_DB"), []
os.environ["KERZEN_DB"] = str(mini)
md.download = lambda syms, intervall, **kw: geholt.append((sorted(syms), kw)) or {s: K[s] for s in syms}
tabelle = ep.backtest("2026-06-01")
md.download = lambda *a, **kw: 1 / 0
with contextlib.redirect_stdout(io.StringIO()) as schirm:
    ohne_netz = ep.backtest("2026-06-01")
md.download = echt_download
os.environ.pop("KERZEN_DB") if umgebung is None else os.environ.update(KERZEN_DB=umgebung)
ok("Backtest: Nasdaq aus dem Archiv, der Rest samt IUSM von Yahoo mit der Spalte `wert`, frueh genug fuer den Durchschnitt",
   geholt == [(sorted((SXR8, EXS1, GLD, IUSM, XEON)), dict(start="2025-04-27", wert=True))], geholt)
b = ep.rechnen(D, K, "2026-06-01")
ok("Backtest: D steht mit denselben Zahlen in der Tabelle", f"| {D.titel} | " in tabelle and f" | {len(b.orders)} |" in next(z for z in tabelle.splitlines() if D.titel in z)
   and zeilen_von(tabelle) == JE_TAKTIK and "nan" not in tabelle, tabelle)
ok("Backtest ohne Netz: die vier anderen Taktiken aus dem Archiv, bei D steht, was fehlt", "keine Kurse für SXR8.DE, EXS1.DE, 4GLD.DE, IUSM.DE, XEON.DE" in ohne_netz
   and ohne_netz.count("keine Kurse") == 1 and zeilen_von(ohne_netz) == JE_TAKTIK and "Yahoo liefert nichts (ZeroDivisionError" in schirm.getvalue(), ohne_netz)

datei = lambda s: DATEN / "forschung" / f"{s.replace('^', '_')}.csv.gz"
if all(datei(s).exists() for s in ALLE):
    echt = {}
    for s in ALLE:
        x = pd.read_csv(datei(s), parse_dates=["datum"], index_col="datum").rename(columns={"adj": "wert"}).dropna(subset=["close"])
        echt[s] = x[["open", "high", "low", "close", "volume", "wert"]].loc["2010-11-01" if s != NASDAQ else "2010-01-01":]     # davor ist SXRV fehlerhaft
    k = ep.Konto(D)
    gerundet = lambda bis: {s[:4]: round(z * 100, 1) for s, z in D.ziel(k.schlusskurse(echt, T(bis)))[0].items()}
    ok("Pruefpunkte: Soll an den vier Tagen aus dem Regeltext", [gerundet(x) for x in ("2013-01-01", "2020-03-01", "2020-03-31", "2020-11-30")]
       == [{"SXRV": 23.3, "EXS1": 15}, {"SXRV": 46.8, "IUSM": 15}, {"4GLD": 15, "IUSM": 15}, {"SXRV": 74.2, "SXR8": 15}])
    ok("Pruefpunkte: Soll am 2026-12-23 und mit dem US-Schluss vom 2026-12-24", gerundet("2026-12-22") == {"SXR8": 15, "IUSM": 15}
       and gerundet("2026-12-24") == {"SXRV": 16.0, "SXR8": 15, "IUSM": 15})
    b = ep.rechnen(D, echt, "2020-01-02", "2020-12-31")
    anfang = [(o["datum"][5:], o["etf"][:4], round(o["anteil_nachher"] * 100)) for o in b.orders[:15]]
    ok("Pruefpunkte: Ablauf 2020 mit 53 Orders", len(b.orders) == 53 and anfang == [
        ("01-02", "SXR8", 15), ("01-02", "SXRV", 85), ("02-03", "SXR8", 0), ("02-03", "4GLD", 15), ("02-25", "SXRV", 75), ("02-26", "SXRV", 53),
        ("03-02", "4GLD", 0), ("03-02", "SXRV", 47), ("03-02", "IUSM", 15), ("03-03", "SXRV", 42), ("03-10", "SXRV", 15), ("03-11", "SXRV", 34),
        ("03-12", "SXRV", 15), ("04-01", "SXRV", 0), ("04-01", "4GLD", 15)], anfang)
    for von, bis, monat_, tief, verkaeufe, orders in (("2013-01-02", "2020-12-30", 1.036, -15.07, 153, 312), ("2021-01-04", "2026-12-23", 1.185, -12.52, 112, 230)):
        b = ep.rechnen(D, echt, von, bis)
        z = ep.kennzahlen(b.verlauf)
        ok(f"Pruefpunkte: {von} bis {bis}: {z['monat_pct']:.3f} % im Monat, {z['max_dd_pct']:.2f} %, {len(b.orders)} Orders", round(z["monat_pct"], 3) == monat_
           and round(z["max_dd_pct"], 2) == tief and sum(o["seite"] == "VERKAUF" for o in b.orders) == verkaeufe and len(b.orders) == orders, z)
        assert wie_gegenrechnung(b, echt, von, bis, 1e-6), von    # Yahoo rundet `wert`, daher hier nicht genauer
else:
    print("--  ohne Forschungsdateien: Pruefpunkte aus dem Regeltext ausgelassen")

print(f"\nAlle {n_ok} Pruefungen bestanden.")
