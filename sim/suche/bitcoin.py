"""Daten für Suche 8: Bitcoin zu festen Uhrzeiten, das Soll nach derselben Regel wie Kandidat A und erfundene Märkte mit Bitcoins Schwankung.

  python -m sim.suche.bitcoin            fehlende Dateien holen (nur bis Ende 2020), danach Güte und Jahreszahlen zeigen, noch keine Taktik

Quellen (frei, ohne Schlüssel)
  Bitstamp     BTC/USD, Stundenkerzen ab 18.8.2011. Damit wird gerechnet
  Yahoo        BTC-USD, Tageskurse ab 17.9.2014, nur zur Kontrolle
  Coin Metrics Tageskurs (Mittel mehrerer Börsen) 2011 bis 2014, nur zur Kontrolle der Jahre davor
Ablage: FORSCHUNG_DIR/bitcoin/ mit eigener bestand.json. Die anderen Dateien in FORSCHUNG_DIR bleiben unberührt.
Siegel: Alles wird schon beim Abruf und noch einmal beim Speichern am 31.12.2020 abgeschnitten. Was nicht auf der Platte liegt, kann niemand ansehen.

Drei Kurse je Werktag (Montag bis Freitag, auch an Feiertagen, denn Bitcoin wird immer gehandelt), alle in deutscher Zeit:
  22:00   Signal. Letzter Kurs vor 22 Uhr, das ist der Schluss der US-Börse, genau wie bei A
   9:00   Handel. Erster Kurs ab 9 Uhr, Eröffnung an Xetra
  17:30   Kontostand zum Xetra-Schluss. Mitte aus Anfang und Ende der Stundenkerze von 17 bis 18 Uhr
Am Wochenende läuft Bitcoin weiter: Zwischen Freitag 17:30 und Montag 9 Uhr liegen 63,5 Stunden, in denen das Depot nichts tun kann. Diese Bewegung
steckt im Schritt „über Nacht“ des Montags.

Alle Rechnungen laufen auf den Logarithmen der drei Schritte je Werktag: Nacht (22 bis 9 Uhr), Tag (9 bis 17:30), Abend (17:30 bis 22 Uhr). Ein
erfundener Markt ist dieselbe Liste in anderer Reihenfolge, ein Abschlag zieht von jedem Schritt etwas ab, das zu seiner Länge in Stunden passt.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from sim.suche import daten, quellen
from sim.suche.bausteine import KANDIDAT_A
from sim.suche.standbein import Strecke
from sim.suche.zweiter_platz import Wege

BIS, NACH = "2020-12-31", daten.SIEGEL_AB               # letzter erlaubter Tag und der erste versiegelte (Zeiten in UTC)
BITSTAMP = "https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=3600&limit=1000&start={}&end={}"
COINMETRICS = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=PriceUSD&start_time=2011-08-18&end_time=2014-12-31&frequency=1d&page_size=10000"
AB = pd.Timestamp("2011-08-18", tz="UTC")
STUNDE = 3600
ZEITZONE = "Europe/Berlin"
UHR = {"handel": 9, "schluss": 17, "signal": 21}        # Beginn der Stundenkerze in deutscher Zeit. Der letzte Kurs vor 22 Uhr ist das Ende der Kerze von 21 Uhr
GEBUEHR = 1.0                                           # % im Jahr, wird täglich vom ETP abgezogen
JAHR_H = 24 * 365.25                                    # Stunden je Jahr
LAENGEN, FENSTER, ZIEL = KANDIDAT_A["trend"]["laengen"], KANDIDAT_A["schwankung"]["fenster"], KANDIDAT_A["schwankung"]["ziel"]          # 50/150/200, 20 Tage, 20 %
WOCHE = 5                                               # Werktage


# ---------------------------------------------------------------------------
# Holen und ablegen
def ordner():
    return quellen.ordner() / "bitcoin"


def _ablegen(name: str, df: pd.DataFrame, quelle: str) -> dict:
    df = df[df.index < pd.Timestamp(NACH, tz=df.index.tz)]
    if df.empty:
        raise ValueError(f"{name}: keine Daten bis {BIS}")
    p, stempel = ordner() / f"{name}.csv.gz", datetime.now().strftime("%Y-%m-%d_%H%M%S")
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        alt = ordner() / "alt" / stempel
        alt.mkdir(parents=True, exist_ok=True)
        p.rename(alt / p.name)
    df.to_csv(p, index_label="zeit", compression="gzip")
    return dict(quelle=quelle, geholt=stempel, zeilen=len(df), von=str(df.index[0]), bis=str(df.index[-1]))


def _http(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}), timeout=60) as r:
        return r.read()


def stundenkerzen(von: pd.Timestamp, bis: pd.Timestamp, hole=_http, pause: float = 1.0, versuche: int = 4) -> pd.DataFrame:
    """Alle Stundenkerzen von `von` bis `bis` (Beginn der letzten Kerze). Gefragt wird nie nach einer späteren Zeit."""
    a, ende, z = int(von.timestamp()), int(bis.timestamp()), []
    while a <= ende:
        b = min(a + 999 * STUNDE, ende)
        for versuch in range(versuche):
            try:
                z += json.loads(hole(BITSTAMP.format(a, b)))["data"]["ohlc"]
                break
            except Exception as e:
                if versuch == versuche - 1:
                    raise
                print(f"  noch einmal nach {type(e).__name__}", flush=True)
                time.sleep(5 * (versuch + 1))
        a = b + STUNDE
        time.sleep(pause)
    d = pd.DataFrame(z).astype(float)
    d.index = pd.to_datetime(d.pop("timestamp").astype("int64"), unit="s", utc=True)
    d = d[~d.index.duplicated(keep="last")].sort_index()
    return d[(d.index >= von) & (d.index <= bis)]


def holen(neu: bool = False) -> dict:
    p = ordner() / "bestand.json"
    b = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def fehlt(n):
        return neu or not (ordner() / f"{n}.csv.gz").exists()
    if fehlt("BITSTAMP_1h"):
        b["BITSTAMP_1h"] = _ablegen("BITSTAMP_1h", stundenkerzen(AB, pd.Timestamp(BIS + " 23:00", tz="UTC")), "bitstamp.net, BTC/USD, Stundenkerzen")
    if fehlt("YAHOO_1d"):
        import yfinance as yf
        d = yf.download("BTC-USD", start="2014-09-17", end="2021-01-01", interval="1d", auto_adjust=False, progress=False, multi_level_index=False)
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        b["YAHOO_1d"] = _ablegen("YAHOO_1d", d[["Close"]].rename(columns={"Close": "close"}).dropna(), "yahoo, BTC-USD")
    if fehlt("COINMETRICS_1d"):
        z = json.loads(_http(COINMETRICS))["data"]
        d = pd.DataFrame({"close": [float(x["PriceUSD"]) for x in z]}, index=pd.to_datetime([x["time"][:10] for x in z]))
        b["COINMETRICS_1d"] = _ablegen("COINMETRICS_1d", d, "community-api.coinmetrics.io, PriceUSD")
    ordner().mkdir(parents=True, exist_ok=True)
    neu_p = p.with_suffix(".neu")
    neu_p.write_text(json.dumps(b, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(neu_p, p)
    return b


def lies(name: str) -> pd.DataFrame:
    p = ordner() / f"{name}.csv.gz"
    if not p.exists():
        raise FileNotFoundError(f"{p} fehlt. Erst holen: python -m sim.suche.bitcoin")
    d = pd.read_csv(p, index_col="zeit", parse_dates=["zeit"], compression="gzip")
    if d.index[-1] >= pd.Timestamp(NACH, tz=d.index.tz):
        raise ValueError(f"{name}: Kurse nach {BIS} auf der Platte, das Siegel wäre gebrochen")
    return d


# ---------------------------------------------------------------------------
# Von Stundenkerzen zu drei Schritten je Werktag
@dataclass
class Kurse:
    """Werktage und je Werktag drei Schritte (Logarithmus): Nacht, Tag, Abend. stunden: wie lange jeder Schritt dauert."""
    tage: np.ndarray             # (W,) Tage seit 1970, nur Montag bis Freitag
    schritte: np.ndarray         # (W,3), der erste Werktag beginnt bei null
    stunden: np.ndarray          # (W,3)
    start: float                 # Kurs in Dollar um 22 Uhr am ersten Werktag


def _uhrzeit(tage: pd.DatetimeIndex, stunde: int) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(tage.to_numpy() + np.timedelta64(stunde, "h")).tz_localize(ZEITZONE).tz_convert("UTC")


def _stunden(t: pd.DatetimeIndex) -> np.ndarray:
    """Stunden seit 1970."""
    return t.tz_convert(None).to_numpy().astype("datetime64[s]").astype(np.int64) / STUNDE


def kurse(d: pd.DataFrame) -> Kurse:
    """d: Stundenkerzen mit UTC-Zeit, ohne Lücke."""
    if not (np.diff(_stunden(d.index)) == 1).all():
        raise ValueError("Stundenkerzen mit Lücke")
    erster, letzter = (x.tz_convert(ZEITZONE).tz_localize(None).normalize() for x in (d.index[0], d.index[-1]))
    t = pd.bdate_range(erster, letzter)
    z = {n: _uhrzeit(t, h) for n, h in UHR.items()}
    gut = (z["handel"] >= d.index[0]) & (z["signal"] <= d.index[-1])
    t, z = t[gut], {n: x[gut] for n, x in z.items()}
    p9 = d["open"].reindex(z["handel"]).to_numpy()
    k = d.reindex(z["schluss"])
    p17 = ((k["open"] + k["close"]) / 2).to_numpy()
    p22 = d["close"].reindex(z["signal"]).to_numpy()
    s22 = _stunden(z["signal"]) + 1
    s9, s17 = s22 - 13, s22 - 4.5
    alles = np.log(np.stack([p9, p17, p22], 1))
    if not np.isfinite(alles).all():
        raise ValueError("fehlende Kurse")
    x, h = np.zeros_like(alles), np.zeros_like(alles)
    x[1:, 0], h[1:, 0] = alles[1:, 0] - alles[:-1, 2], s9[1:] - s22[:-1]
    x[1:, 1:], h[1:, 1:] = np.diff(alles[1:], axis=1), np.stack([s17 - s9, s22 - s17], 1)[1:]
    return Kurse(t.to_numpy().astype("datetime64[D]").astype(np.int64), x, h, float(p22[0]))


def ab_montag(k: Kurse, von: str) -> Kurse:
    """Erst ab dem ersten Montag an oder nach `von`. So beginnen alle Wochen-Stücke am Montag."""
    i = int(np.searchsorted(k.tage, daten.tag(von)))
    i += int(np.argmax((k.tage[i:] + 3) % 7 == 0))                                                 # 1970-01-01 war ein Donnerstag
    x, h = k.schritte[i:].copy(), k.stunden[i:].copy()
    return Kurse(k.tage[i:], x, h, k.start * float(np.exp(k.schritte[:i].sum())))


def bis_tag(k: Kurse, tag: int) -> Kurse:
    """Alles nach `tag` wegschneiden (Test: kein Blick in die Zukunft)."""
    n = int(np.searchsorted(k.tage, tag, side="right"))
    return Kurse(k.tage[:n], k.schritte[:n], k.stunden[:n], k.start)


# ---------------------------------------------------------------------------
# Abschlag, Mehrertrag, Kursanstieg im Jahr
def abziehen(k: Kurse, c) -> np.ndarray:
    """Schritte nach Abzug von c (Logarithmus je Jahr, Zahl oder (N,)), verteilt nach der Dauer jedes Schritts. (W,3) oder (W,3,N)."""
    h = np.divide(k.stunden, JAHR_H)
    return np.subtract(k.schritte, np.multiply(h, c)) if np.ndim(c) == 0 else np.subtract(k.schritte[:, :, None], np.multiply(h[:, :, None], np.asarray(c)))


def zins_je_werktag(k: Kurse, R: dict) -> np.ndarray:
    """US-Geldmarkt von 22 Uhr bis 22 Uhr, als Rendite je Werktag (der erste Werktag 0)."""
    z = R["geldmarkt_us"]
    x = daten._asof(k.tage, z.tage, z.tr)
    return np.concatenate([[0.0], x[1:] / x[:-1] - 1])


def _bereich(k: Kurse, von, bis) -> slice:
    return slice(int(np.searchsorted(k.tage, daten.tag(von))), int(np.searchsorted(k.tage, daten.tag(bis), side="right")))


def mehrertrag(k: Kurse, zins: np.ndarray, von, bis, c: float = 0.0) -> float:
    """Durchschnittliche Tagesrendite über den US-Geldmarkt, aufs Jahr hochgerechnet (0,5 = 50 % im Jahr, ohne Zinseszins)."""
    s = _bereich(k, von, bis)
    r = np.exp(abziehen(k, c)[s].sum(1)) - 1
    return float((r - zins[s]).sum() / (k.stunden[s].sum() / JAHR_H))


def anstieg(k: Kurse, von, bis, c: float = 0.0) -> float:
    """Kursanstieg im Jahr mit Zinseszins (0,5 = 50 % im Jahr), in Dollar."""
    s = _bereich(k, von, bis)
    return float(np.exp(abziehen(k, c)[s].sum() / (k.stunden[s].sum() / JAHR_H)) - 1)


def _loese(f, ziel: float, a: float = -5.0, b: float = 20.0) -> float:
    """f fällt mit c. Gesucht ist c mit f(c) = ziel."""
    for _ in range(100):
        m = (a + b) / 2
        a, b = (m, b) if f(m) > ziel else (a, m)
    return (a + b) / 2


def abschlag_fuer_anteil(k: Kurse, zins, von, bis, anteil: float) -> float:
    """Abzug je Jahr, nach dem Bitcoin von seinem Mehrertrag im Zeitraum nur noch `anteil` behält (0,5 = die Hälfte)."""
    ganz = mehrertrag(k, zins, von, bis)
    return 0.0 if anteil == 1 else _loese(lambda c: mehrertrag(k, zins, von, bis, c), anteil * ganz)


def abschlag_fuer_anstieg(k: Kurse, von, bis, ziel: float) -> float:
    """Abzug je Jahr, nach dem der Kurs im Zeitraum im Jahr um `ziel` steigt (0,2 = 20 %)."""
    return float(np.log1p(anstieg(k, von, bis)) - np.log1p(ziel))


# ---------------------------------------------------------------------------
# Kursverlauf und Soll, für einen oder viele Märkte auf einmal
def verlauf(schritte: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Logarithmus des Kurses um 9:00, 17:30 und 22:00 Uhr, je (W,N). Der Kurs beginnt bei 1."""
    x = schritte[:, :, None] if schritte.ndim == 2 else schritte
    c = np.cumsum(x.reshape(-1, x.shape[2]), axis=0)
    return c[0::3], c[1::3], c[2::3]


def _mittel(x: np.ndarray, n: int) -> np.ndarray:
    """Durchschnitt der letzten n Zeilen, leer solange nicht alle n da sind. Wie bausteine.gleitmittel, nur spaltenweise."""
    s, m = np.cumsum(x, axis=0), np.full_like(x, np.nan)
    m[n - 1:n] = np.divide(s[n - 1:n], n)
    m[n:] = np.divide(np.subtract(s[n:], s[:-n]), n)
    return m


def trend_anteil(ln22: np.ndarray, laengen=LAENGEN) -> np.ndarray:
    """Anteil der drei Durchschnitte, über denen der Kurs liegt (0, ⅓, ⅔, 1). Der heutige Kurs zählt im Durchschnitt mit."""
    p, out = np.exp(np.subtract(ln22, ln22[:1])), np.zeros_like(ln22)
    with np.errstate(invalid="ignore"):
        for n in laengen:
            out += np.greater(p, _mittel(p, n))
    out /= len(laengen)
    return out


def schwankung(ln22: np.ndarray, n: int = FENSTER) -> np.ndarray:
    """Standardabweichung der letzten n Tagesrenditen mal Wurzel 252, in %. Montag enthält das Wochenende."""
    r = np.full_like(ln22, np.nan)
    r[1:] = np.diff(ln22, axis=0)
    out = np.full_like(ln22, np.nan)
    m1, m2 = _mittel(r[1:], n), _mittel(np.multiply(r[1:], r[1:]), n)
    out[1:] = 100 * np.sqrt(np.maximum(np.subtract(m2, np.multiply(m1, m1)), 0.0) * (n / (n - 1) * 252))
    return out


@dataclass(frozen=True)
class Regel:
    """Drittel über den Durchschnitten, mal min(1, ziel / Schwankung). ziel None: ohne Bremse."""
    laengen: tuple = LAENGEN
    fenster: int = FENSTER
    ziel: float | None = ZIEL


WIE_A, DRITTEL = Regel(), Regel(ziel=None)               # Spalte 0 und 1 des Solls


def soll(ln22: np.ndarray, regeln=(WIE_A, DRITTEL)) -> np.ndarray:
    """Soll als Anteil des Platzes, (W,N,Regeln). Solange ein Durchschnitt oder die Schwankung fehlt, ist es 0."""
    out, teile = np.empty((*ln22.shape, len(regeln))), {}
    for i, q in enumerate(regeln):
        if q.laengen not in teile:
            teile[q.laengen] = trend_anteil(ln22, q.laengen)
        out[:, :, i] = teile[q.laengen]
        if q.ziel is not None:
            if q.fenster not in teile:
                teile[q.fenster] = schwankung(ln22, q.fenster)
            out[1:, :, i] *= np.minimum(1.0, np.divide(q.ziel, np.maximum(np.nan_to_num(teile[q.fenster][1:], nan=np.inf), 1e-9)))
        out[:max(max(q.laengen), q.fenster + 1) - 1, :, i] = 0.0
    return out


def auf_handelstage(k: Kurse, st: Strecke, x22: np.ndarray) -> np.ndarray:
    """Was um 22 Uhr des letzten Werktags vor jedem Handelstag bekannt war. x22: eine Zeile je Werktag."""
    return x22[np.searchsorted(k.tage, st.tage) - 1]


def wege(k: Kurse, schritte: np.ndarray, st: Strecke, R: dict, gebuehr: float = GEBUEHR, regeln=(WIE_A, DRITTEL), soll22: np.ndarray | None = None) -> Wege:
    """Bitcoin auf den Handelstagen von A, in Euro und nach Gebühr. schritte: (W,3) oder (W,3,N) auf den Werktagen von k. soll22: fertiges Soll je Werktag, sonst nach der Regel.

    Das Soll eines Handelstags stammt vom letzten Werktag davor, 22 Uhr. Umgerechnet wird um 9 Uhr mit dem Dollarkurs des Vortags, zum Schluss mit dem des Tages."""
    ln9, ln17, ln22 = verlauf(schritte)
    vortag = int(st.korb.welt.tage[int(np.searchsorted(st.korb.welt.tage, st.tage[0])) - 1])
    alle = np.concatenate([[vortag], st.tage])
    i = np.searchsorted(k.tage, alle)
    if i[-1] >= len(k.tage) or not (k.tage[i] == alle).all():
        raise ValueError("Handelstag ohne Bitcoin-Kurs")
    fx = R["eur_je_usd"]
    heute, davor = daten._asof(alle, fx.tage, fx.close), daten._asof(alle[1:] - 1, fx.tage, fx.close)
    pause = (1 - gebuehr / 100) ** (np.diff(alle) / 365.25)
    nacht = np.exp(np.subtract(ln9[i[1:]], ln17[i[:-1]]))
    nacht *= (davor / heute[:-1] * pause)[:, None]
    tag = np.exp(np.subtract(ln17[i[1:]], ln9[i[1:]]))
    tag *= (heute[1:] / davor)[:, None]
    s = soll(ln22, regeln) if soll22 is None else soll22
    return Wege(nacht, tag, auf_handelstage(k, st, s))


# ---------------------------------------------------------------------------
# Erfundene Märkte: dieselben Wochen in anderer Reihenfolge
def topf(k: Kurse, von, bis) -> tuple[np.ndarray, np.ndarray]:
    """Alle vollen Wochen (Montag bis Freitag) im Zeitraum: Schritte und Stunden, je (Wochen,5,3)."""
    q = ab_montag(k, von)
    n = int(np.searchsorted(q.tage, daten.tag(bis), side="right")) // WOCHE
    x, h = q.schritte[:n * WOCHE].reshape(n, WOCHE, 3).copy(), q.stunden[:n * WOCHE].reshape(n, WOCHE, 3).copy()
    if not (np.diff(q.tage[:n * WOCHE].reshape(n, WOCHE), axis=1) == 1).all():
        raise ValueError("Wochen nicht vollständig")
    return x, h


def mit_mehrertrag(x: np.ndarray, h: np.ndarray, zins_jahr: float = 0.0, mehr: float = 0.0) -> np.ndarray:
    """Wochen so abgesenkt, dass die durchschnittliche Tagesrendite im Jahr genau zins_jahr + mehr beträgt (Bruchteil, ohne Zinseszins).
    Mit mehr = 0 hat Bitcoin keinen Mehrertrag mehr: Wer ihn hält, verdient im Durchschnitt nur den Geldmarktzins."""
    jahre, je = h.sum() / JAHR_H, np.divide(h, JAHR_H)
    c = _loese(lambda c: (np.exp(np.subtract(x, c * je).sum(2)) - 1).sum() / jahre, zins_jahr + mehr)
    return np.subtract(x, c * je)


def wochen_ziehen(zahl: int, wochen: int, stueck: int, n: int, rng) -> np.ndarray:
    """Nummern der gezogenen Wochen (wochen,n): Stücke aus `stueck` aufeinanderfolgenden Wochen, am Ende des Topfs geht es vorn weiter."""
    i = rng.integers(0, zahl, (-(-wochen // stueck), 1, n)) + np.arange(stueck)[None, :, None]
    return i.reshape(-1, n)[:wochen] % zahl


def zusammensetzen(x: np.ndarray, nummern: np.ndarray, tage: int) -> np.ndarray:
    """Aus gezogenen Wochen werden Schritte (tage,3,N), Montag bleibt Montag."""
    y = x[nummern]                                                              # (Wochen,N,5,3)
    return y.transpose(0, 2, 3, 1).reshape(-1, 3, nummern.shape[1])[:tage]


def phasen(wochen: int, n: int, laenge: float, rng) -> np.ndarray:
    """+1 in guten, -1 in schlechten Phasen, je Woche und Markt. Jede Phase dauert im Mittel `laenge` Wochen, höchstens das Dreifache, mindestens ein Drittel."""
    out = np.empty((wochen, n))
    for j in range(n):
        v, i = (1.0 if rng.random() < 0.5 else -1.0), -int(rng.integers(0, max(int(laenge), 1)))
        while i < wochen:
            d = int(round(laenge * rng.uniform(1 / 3, 5 / 3)))
            out[max(i, 0):max(i + d, 0), j] = v
            i, v = i + d, -v
    return out


# ---------------------------------------------------------------------------
def kontrolle(d: pd.DataFrame) -> list[str]:
    """Bitstamp um 0 Uhr UTC gegen die Tageskurse der anderen Quellen."""
    out = []
    mitternacht = d["close"][d.index.hour == 23]
    mitternacht.index = mitternacht.index.tz_localize(None).normalize()
    for n in ("COINMETRICS_1d", "YAHOO_1d"):
        x = lies(n)["close"]
        q = (mitternacht / x).dropna()
        a = np.abs(np.log(q))
        r = np.log(pd.concat([mitternacht, x], axis=1, join="inner")).diff().dropna()
        out.append(f"{n}: {len(q)} gemeinsame Tage {q.index[0].date()} bis {q.index[-1].date()}, Bitstamp im Mittel {100 * float(np.log(q).mean()):+.2f} %, Abstand in der Mitte {100 * float(a.median()):.2f} %, "
                   f"über 5 % an {int((a > 0.05).sum())} Tagen ({', '.join(f'{i.date()} {100 * v:.0f} %' for i, v in a.sort_values(ascending=False).head(6).items())}), Gleichlauf der Tagesrenditen {float(r.corr().iloc[0, 1]):.3f}")
    return out


def bericht(R: dict) -> list[str]:
    """Güte der Daten und Bitcoin selbst, bis Ende 2020. Keine Taktik."""
    d = lies("BITSTAMP_1h")
    k = kurse(d)
    leer = d["volume"] == 0
    out = [f"Bitstamp: {len(d)} Stundenkerzen {d.index[0]} bis {d.index[-1]}, ohne Umsatz: " + ", ".join(f"{j}: {100 * x:.0f} %" for j, x in leer.groupby(d.index.year).mean().items())]
    g = (leer != leer.shift()).cumsum()[leer]
    lang = g.value_counts().head(5)
    out.append("Längste Zeiten ohne Umsatz: " + ", ".join(f"{g.index[g == i][0]:%Y-%m-%d %H Uhr} {n} Stunden" for i, n in lang.items()))
    out += kontrolle(d)
    zins = zins_je_werktag(k, R)
    ln = verlauf(k.schritte)[2][:, 0]
    r = np.exp(k.schritte.sum(1)) - 1
    jahr = daten.kalender(k.tage).year.to_numpy()
    out += ["", "| Jahr | Kurs in Dollar am Ende | Ergebnis | Schwankung im Jahr | größter Rücksetzer (22 Uhr) |", "|---|---|---|---|---|"]
    for j in range(2012, 2021):
        i = np.flatnonzero(jahr == j)
        e = np.exp(ln[i[0] - 1:i[-1] + 1] - ln[i[0] - 1])
        out.append(f"| {j} | {k.start * np.exp(ln[i[-1]]):.0f} | {100 * (e[-1] - 1):.0f} % | {100 * np.diff(np.log(e)).std(ddof=1) * 252 ** 0.5:.0f} % | {100 * (e / np.maximum.accumulate(e) - 1).min():.0f} % |")
    out.append("")
    for von, bis in (("2013-01-01", BIS), ("2013-01-01", "2016-12-31"), ("2017-01-01", BIS)):
        s = _bereich(k, von, bis)
        out.append(f"{von[:4]}–{bis[:4]}: Kursanstieg {100 * anstieg(k, von, bis):.0f} % im Jahr, Mehrertrag (Durchschnitt der Tage, ohne Zinseszins) {100 * mehrertrag(k, zins, von, bis):.0f} % im Jahr, "
                   f"Schwankung {100 * k.schritte[s].sum(1).std(ddof=1) * 252 ** 0.5:.0f} %, bester Tag {100 * r[s].max():+.0f} %, schlechtester {100 * r[s].min():.0f} %, "
                   f"Wochenenden (Fr 22 bis Mo 9 Uhr) {100 * (np.exp(k.schritte[s, 0][k.stunden[s, 0] > 24].min()) - 1):.0f} bis {100 * (np.exp(k.schritte[s, 0][k.stunden[s, 0] > 24].max()) - 1):+.0f} %")
    return out


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    holen()
    print("\n".join(bericht(daten.reihen())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
