"""Daten für Suche 11: Was bringt und was kostet es, den Nasdaq-100 gegen den Dollar abzusichern?

  python -m sim.suche.waehrung          fehlende Dateien holen, danach Güte, Zinsen und gemessenen Aufschlag zeigen (nur bis Ende 2020, keine Taktik)

Wer absichert, verkauft Dollar auf Termin. Er bekommt dann die Kursbewegung des Dollars nicht mehr mit, dafür aber den Zins in Deutschland
statt des Zinses in den USA. Liegt der US-Zins höher, kostet Absichern also jeden Tag Geld, liegt er tiefer, bringt es welches.

Quellen (frei, ohne Schlüssel)
  Bundesbank     Dreimonatsgeld in Frankfurt, Monatsmittel 1959-12 bis 2012-05 (früher SU0107), und Euribor für drei Monate ab 1998-12 (früher SU0316).
                 Dazu Pfund, Yen und Franken in DM und in Euro, täglich.
  US-Notenbank   Zins für Dreimonats-Dollar unter Banken außerhalb der USA („Eurodollar“), täglich 1971-01 bis 2016-10 (Veröffentlichung H.15)
  Yahoo          drei abgesicherte Nasdaq-100-ETFs in Euro, nur um den Aufschlag zu messen
Ablage: FORSCHUNG_DIR/waehrung/ mit eigener bestand.json. Die anderen Dateien in FORSCHUNG_DIR bleiben unberührt.
Siegel: Alles wird schon beim Speichern am 31.12.2020 abgeschnitten. Was nicht auf der Platte liegt, kann niemand ansehen.

So wird gerechnet
  Zins           Monatsmittel des VORMONATS. Deutschland: Frankfurt bis 1998, danach Euribor. USA: Eurodollar bis September 2016, danach Schatzwechsel
                 (^IRX) plus der mittlere Abstand der beiden von 2010 bis September 2016. Der Schatzwechsel allein läge zu tief, bis 1990 um 1,5 Punkte im Jahr:
                 Absichern sähe dann viel zu billig aus.
  Aufschlag      0,4 % im Jahr für höhere ETF-Gebühr, Tauschgeschäft und monatliches Rollen. Gemessen an den drei echten ETFs: siehe `aufschlag_messen`.
  bis Ende 1974  Absichern bringt nie Geld, höchstens kostet es welches. Deutschland hielt Kapital aus dem Ausland damals mit Verboten fern. Der Zins in
                 Frankfurt lag deshalb höher als der Zins, den man im Termingeschäft wirklich bekam.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from datetime import datetime

import numpy as np
import pandas as pd

from sim.suche import daten, quellen
from sim.suche.daten import Reihe, tag

BIS = "2020-12-31"
AUFSCHLAG = 0.4                               # % im Jahr
ZINS_TAUSCH = "2016-10"                       # ab diesem Monat gibt es den Eurodollar-Zins nicht mehr
ABSTAND_AUS = ("2010-01", "2016-09")          # aus dieser Zeit kommt der Abstand zwischen Eurodollar und Schatzwechsel
KONTROLLEN_BIS = "1975-01-01"                 # davor bringt Absichern nie Geld
ZINSTAGE_360_BIS = "1990-07-01"               # davor zählte das Geldmarktjahr in Deutschland 360 statt 365 Zinstage
BUNDESBANK = {"DE_FRANKFURT_3M": "BBIG1/M.D0.EUR.MMKT.GMFFM.M03.AVE.MA", "DE_EURIBOR_3M": "BBIG1/M.D0.EUR.MMKT.EURIBOR.M03.AVE.MA",
              "GBPDEM": "BBEX3/D.GBP.DEM.AA.AC.000", "JPYDEM": "BBEX3/D.JPY.DEM.AA.AC.000", "CHFDEM": "BBEX3/D.CHF.DEM.AA.AC.000",
              "EURGBP": "BBEX3/D.GBP.EUR.BB.AC.000", "EURJPY": "BBEX3/D.JPY.EUR.BB.AC.000", "EURCHF": "BBEX3/D.CHF.EUR.BB.AC.000"}
H15 = "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&filetype=zip"
EURODOLLAR = "RILSPDEPM03_N.B"
ETFS = {"NQSE.DE": "iShares, Xetra", "EQEU.DE": "Invesco, Xetra", "NDXH.PA": "Amundi, Paris"}
ANDERE = {"gbp": ("GBPDEM", "EURGBP", 1), "jpy": ("JPYDEM", "EURJPY", 100), "chf": ("CHFDEM", "EURCHF", 100)}      # DM-Kurs gilt für so viele Einheiten


# ---------------------------------------------------------------------------
# Holen und ablegen
def ordner():
    return quellen.ordner() / "waehrung"


def _ablegen(name: str, df: pd.DataFrame, quelle: str) -> dict:
    df = df[df.index <= BIS]
    if df.empty:
        raise ValueError(f"{name}: keine Daten bis {BIS}")
    p, stempel = ordner() / f"{name}.csv.gz", datetime.now().strftime("%Y-%m-%d_%H%M%S")
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        alt = ordner() / "alt" / stempel
        alt.mkdir(parents=True, exist_ok=True)
        p.rename(alt / p.name)
    df.to_csv(p, index_label="datum", compression="gzip")
    return dict(quelle=quelle, geholt=stempel, zeilen=len(df), von=str(df.index[0].date()), bis=str(df.index[-1].date()))


def bundesbank_lesen(roh: str) -> pd.DataFrame:
    """Zeilen wie „1971-01;7,5;“ oder „1971-01-04;3,6480;“. Ein Punkt steht für „kein Wert“. Monate bekommen den Monatsersten als Datum."""
    z = [x.split(";") for x in roh.splitlines() if re.match(r"\d{4}-\d\d(-\d\d)?;", x)]
    v = pd.to_numeric(pd.Series([x[1].replace(",", ".") for x in z]), errors="coerce").to_numpy()
    return pd.DataFrame({"close": v}, index=pd.to_datetime([x[0] if len(x[0]) == 10 else x[0] + "-01" for x in z])).dropna()


def fed_lesen(roh: bytes, reihe: str = EURODOLLAR) -> pd.DataFrame:
    """Eine Reihe aus dem Zins-Paket der US-Notenbank. Alles andere darin wird nicht angesehen und nicht gespeichert."""
    t = zipfile.ZipFile(io.BytesIO(roh)).read("H15_data.xml").decode("utf-8", "replace")
    m = re.search(rf'<[a-z]*:?Series [^>]*SERIES_NAME="(?:H0\.)?{re.escape(reihe)}"[^>]*>(.*?)</[a-z]*:?Series>', t, re.S)
    if not m:
        raise ValueError(f"{reihe} fehlt im Paket der US-Notenbank")
    w = {}
    for a in re.findall(r"<[a-z]*:?Obs ([^>]*)/>", m.group(1)):
        x = dict(re.findall(r'(\w+)="([^"]*)"', a))
        if x["OBS_STATUS"] == "A" and x["TIME_PERIOD"] <= BIS:
            w[x["TIME_PERIOD"]] = float(x["OBS_VALUE"])
    return pd.DataFrame({"close": list(w.values())}, index=pd.to_datetime(list(w)))


def holen(neu: bool = False) -> dict:
    """Fehlende Dateien holen. Bundesbank und Yahoo werden mit Enddatum gefragt, die versiegelte Zeit kommt dort gar nicht erst an."""
    p = ordner() / "bestand.json"
    b = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def fehlt(name):
        return neu or not (ordner() / f"{name}.csv.gz").exists()

    def ablegen(name, df, quelle):
        b[name] = _ablegen(name, df, quelle)
        neu_p = p.with_suffix(".neu")
        neu_p.write_text(json.dumps(b, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(neu_p, p)
    for name, key in BUNDESBANK.items():
        if fehlt(name):
            ende = BIS if "/D." in key else BIS[:7]
            roh = quellen._http(f"https://api.statistiken.bundesbank.de/rest/data/{key}?endPeriod={ende}", "application/vnd.bbk.data+csv;version=1.0.0")
            ablegen(name, bundesbank_lesen(roh.decode("utf-8-sig")), f"bundesbank {key}")
            time.sleep(1)
    if fehlt("US_EURODOLLAR_3M"):
        # ohne einen Programmnamen lehnt der Server der Notenbank die Anfrage ab
        with urllib.request.urlopen(urllib.request.Request(H15, headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}), timeout=120) as r:
            ablegen("US_EURODOLLAR_3M", fed_lesen(r.read()), f"federalreserve.gov, H.15, {EURODOLLAR}")
    offen = [s for s in ETFS if fehlt(s)]
    if offen:
        for s, d in quellen._yahoo(offen, "2021-01-01").items():
            ablegen(s, d, "yahoo")
    return b


def lies(name: str) -> pd.DataFrame:
    p = ordner() / f"{name}.csv.gz"
    if not p.exists():
        raise FileNotFoundError(f"{p} fehlt. Erst holen: python -m sim.suche.waehrung")
    d = pd.read_csv(p, index_col="datum", parse_dates=["datum"], compression="gzip")
    if d.index[-1] > pd.Timestamp(BIS):
        raise ValueError(f"{name}: Werte nach {BIS} auf der Platte, das Siegel wäre gebrochen")
    return d


# ---------------------------------------------------------------------------
# Zinsen und Wechselkurse als Reihen, so wie daten.py sie auch baut
def _monatsmittel(x: pd.Series) -> pd.Series:
    return x.groupby(x.index.to_period("M")).mean()


def schatzwechsel(R: dict) -> pd.Series:
    """US-Schatzwechsel je Monat in %, aus der Geldmarkt-Reihe von daten.py zurückgerechnet. So gilt auch hier der Schnitt am Siegel."""
    r = R["geldmarkt_us"]
    z = 100 * np.divide(np.diff(r.close), r.close[:-1]) * 360 / np.diff(r.tage)
    return _monatsmittel(pd.Series(z, index=daten.kalender(r.tage[:-1])))


def zins_us(R: dict) -> tuple[pd.Series, float]:
    """(Zins für Dreimonats-Dollar unter Banken je Monat, mittlerer Abstand zum Schatzwechsel)."""
    ed, tb = _monatsmittel(lies("US_EURODOLLAR_3M")["close"]), schatzwechsel(R)
    abstand = float((ed - tb).loc[ABSTAND_AUS[0]:ABSTAND_AUS[1]].mean())
    return pd.concat([ed[ed.index < ZINS_TAUSCH], tb[tb.index >= ZINS_TAUSCH] + abstand]), abstand


def zins_de() -> pd.Series:
    a, b = (_monatsmittel(lies(n)["close"]) for n in ("DE_FRANKFURT_3M", "DE_EURIBOR_3M"))
    return pd.concat([a[a.index < "1999-01"], b[b.index >= "1999-01"]])


def _ab_folgemonat(name: str, z: pd.Series) -> Reihe:
    """Ein Monatsmittel ist erst am Ersten des Folgemonats bekannt. Genau dieses Datum bekommt es hier."""
    t = (z.index + 1).to_timestamp().to_numpy().astype("datetime64[D]").astype(np.int64)
    gut = t <= tag(BIS)
    x = z.to_numpy(float)[gut]
    return Reihe(name, t[gut], x, x, np.ones(len(x)))


def reihen(R: dict) -> dict[str, Reihe]:
    """Zinsen (zins_de, zins_us) und Euro je Pfund, Yen und Franken. R: die Reihen aus daten.py."""
    out = {"zins_de": _ab_folgemonat("zins_de", zins_de()), "zins_us": _ab_folgemonat("zins_us", zins_us(R)[0])}
    for n, (dm, eur, einheiten) in ANDERE.items():
        a, b = lies(dm)["close"] / einheiten / daten.DEM_JE_EUR, 1 / lies(eur)["close"]
        d = pd.concat([a[a.index < b.index[0]], b])
        x = d.to_numpy(float)
        out[f"eur_je_{n}"] = Reihe(f"eur_je_{n}", d.index.to_numpy().astype("datetime64[D]").astype(np.int64), x, x, np.ones(len(x)))
    return out


def alle_reihen() -> dict[str, Reihe]:
    """Die geprüften Reihen aus daten.py und die neuen von hier, alles nur bis 2020-12-31."""
    R = daten.reihen()
    return {**R, **reihen(R)}


# ---------------------------------------------------------------------------
# Was Absichern bringt oder kostet
def zins_faktor(tage: np.ndarray, R: dict, aufschlag: float = AUFSCHLAG) -> np.ndarray:
    """Faktor je Handelstag: Zins in Deutschland minus Zins in den USA minus Aufschlag, für die Kalendertage seit dem Handelstag davor. Sätze vom Vortag."""
    de, us = (daten._asof(tage, R[n].tage, R[n].close) for n in ("zins_de", "zins_us"))
    z = np.where(tage < tag(ZINSTAGE_360_BIS), de * 360 / 365, de) - us
    z = np.where(tage < tag(KONTROLLEN_BIS), np.minimum(z, 0.0), z) - aufschlag
    return np.concatenate([[1.0], 1 + z[:-1] / 100 * np.diff(tage) / 360])


def abgesichert(r: Reihe, R: dict, fx: Reihe | None = None, aufschlag: float = AUFSCHLAG) -> Reihe:
    """Dieselbe Anlage, abgesichert gegen den Dollar. Ist r schon in Euro notiert (echter ETF), muss fx = Euro je Dollar mitkommen: Der Wechselkurs wird
    dann herausgerechnet, und zwar an jedem Tag mit dem Kurs DIESES Tages (14:15 Uhr). Wer morgens umsteigt, bekommt die Dollarbewegung also erst ab dem
    Nachmittag los. Der Kurs, aus dem das Signal kam, ist da schon einen Tag alt."""
    f = np.ones(len(r.tage)) if fx is None else daten._asof(r.tage, fx.tage, fx.close)
    return Reihe(r.name + " abgesichert", r.tage, np.divide(r.handel, f), np.divide(r.close, f), np.multiply(r.div, zins_faktor(r.tage, R, aufschlag)))


def aufschlag_messen(R: dict) -> dict:
    """Wie weit bleibt ein echter abgesicherter ETF im Jahr hinter SXRV.DE ohne Dollar plus Zinsunterschied zurück? Nur Tage mit Umsatz.
    gerade: Steigung durch alle Tage, enden: erste gegen letzte 20 Tage, fehler: Streuung der Steigung zwischen Halbjahren geteilt durch die Wurzel ihrer Zahl."""
    out, modell = {}, abgesichert(R["SXRV.DE"], R, R["eur_je_usd"], 0.0)
    for s in ETFS:
        d = lies(s)
        d = d[d["volume"] > 0]
        t = d.index.to_numpy().astype("datetime64[D]").astype(np.int64)
        gut = np.isin(t, modell.tage) & np.isin(t, R["eur_je_usd"].tage)
        t, e, x = t[gut], np.log(d["adj"].to_numpy(float)[gut]), np.log(daten._asof(t[gut], modell.tage, modell.tr))
        jahr, a = (t - t[0]) / 365.25, 100 * (x - e)
        halb = [np.polyfit(jahr[i], a[i], 1)[0] for i in np.array_split(np.arange(len(t)), max(int(2 * jahr[-1]), 2))]
        m = pd.DataFrame({"modell": x, "etf": e}, daten.kalender(t))
        monat, tage = m.resample("ME").last().diff().dropna(), m.diff().dropna()
        out[s] = dict(ab=str(m.index[0].date()), tage=len(t), ohne_umsatz=int((lies(s)["volume"] <= 0).sum()), gerade=float(np.polyfit(jahr, a, 1)[0]),
                      enden=float((a[-20:].mean() - a[:20].mean()) / (jahr[-20:].mean() - jahr[:20].mean())), fehler=float(np.std(halb, ddof=1) / len(halb) ** 0.5),
                      gleichlauf_tag=float(tage.corr().iloc[0, 1]), gleichlauf_monat=float(monat.corr().iloc[0, 1]), abstand_monat=100 * float((monat["etf"] - monat["modell"]).std()))
    return out


def bericht(R: dict) -> list[str]:
    """Güte der Reihen, Zinsen und Aufschlag. Keine Taktik und kein Trend."""
    b = json.loads((ordner() / "bestand.json").read_text(encoding="utf-8"))
    out = [f"{n}: {x['zeilen']} Werte, {x['von']} bis {x['bis']}, {x['quelle']}" for n, x in b.items()]
    us, abstand = zins_us(R)
    de = zins_de()
    for n, x in (("USA", us), ("Deutschland", de)):
        fehlt = pd.period_range("1971-01", "2020-12", freq="M").difference(x.index)
        out.append(f"Zins {n}: {len(x.loc['1971-01':])} Monate ab 1971-01, fehlende Monate: {', '.join(map(str, fehlt)) or 'keine'}")
    ed, tb = _monatsmittel(lies("US_EURODOLLAR_3M")["close"]), schatzwechsel(R)
    out.append(f"Eurodollar minus Schatzwechsel: 1971–1990 {float((ed - tb).loc['1971-01':'1990-12'].mean()):.2f} Punkte, {ABSTAND_AUS[0]} bis {ABSTAND_AUS[1]} {abstand:.3f} Punkte (gilt danach weiter)")
    beide = _monatsmittel(lies("DE_FRANKFURT_3M")["close"]) - _monatsmittel(lies("DE_EURIBOR_3M")["close"])
    out.append(f"Frankfurt minus Euribor, gemeinsame Monate: {float(beide.mean()):+.3f} Punkte, größter Abstand {float(beide.abs().max()):.2f}")
    u = (us - de).dropna().loc["1971-01":]
    out.append("Zins USA minus Deutschland je Jahr: " + ", ".join(f"{j} {v:+.1f}" for j, v in u.groupby(u.index.year).mean().items()))
    out.append(f"Zins USA minus Deutschland im Mittel: 1972–2012 {u.loc['1972':'2012'].mean():+.2f}, 2013–2020 {u.loc['2013':'2020'].mean():+.2f} Punkte, dazu kommt der Aufschlag von {AUFSCHLAG} %")
    fx = R["eur_je_usd"]
    k = pd.Series(fx.close, daten.kalender(fx.tage))
    hoch, tief = k["1985"].idxmax(), k["2008"].idxmin()
    out.append(f"Dollar: {k[hoch] * daten.DEM_JE_EUR:.2f} DM am {hoch.date()}, {k[:'1987-12-31'].iloc[-1] * daten.DEM_JE_EUR:.2f} DM Ende 1987. {k['2001'].max():.3f} € im Jahr 2001 (Höchststand), {k[tief]:.3f} € am {tief.date()}. "
               f"{k[:'2012-12-31'].iloc[-1]:.4f} € Ende 2012, {k.iloc[-1]:.4f} € Ende 2020 ({100 * (k.iloc[-1] / k[:'2012-12-31'].iloc[-1] - 1):+.1f} %)")
    for s, x in aufschlag_messen(R).items():
        out.append(f"{s} ({ETFS[s]}) ab {x['ab']}, {x['tage']} Tage mit Umsatz, {x['ohne_umsatz']} ohne: Aufschlag {x['gerade']:.2f} % im Jahr (Enden {x['enden']:.2f}, Streuung ±{x['fehler']:.2f}), "
                   f"Gleichlauf mit dem Modell je Tag {x['gleichlauf_tag']:.3f}, je Monat {x['gleichlauf_monat']:.4f}, Abstand je Monat {x['abstand_monat']:.2f} %")
    return out


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    holen()
    print("\n".join(bericht(alle_reihen())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
