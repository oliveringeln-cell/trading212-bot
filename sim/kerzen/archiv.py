"""Kerzen-Archiv: selbst Kurse aufnehmen und dauerhaft speichern (Auftrag Oliver 2026-12-19).

  python -m sim.kerzen holen          alles abrufen, was ohne Schluessel geht (Yahoo, Wikipedia), wiederholbar
  python -m sim.kerzen holen --voll   dasselbe, aber Tageskerzen und Dividenden aller Titel ab 1990 neu (macht der erste Lauf
                                      jedes Monats von selbst, das schliesst alte Loecher)
  python -m sim.kerzen bestand        was liegt im Archiv

Datenbank: eigene SQLite-Datei, Pfad aus der Umgebungsvariable KERZEN_DB, sonst data/kerzen/kerzen.db
(nicht im Repo). Es wird nie etwas geloescht; ein spaeterer Abruf derselben Kerze ersetzt sie (die spaetere ist
endgueltiger). Unfertige Kerzen (Ende in der Zukunft) werden nicht gespeichert.

Was geholt wird (Yahoo, nur regulaere Handelszeit, Kurse nicht dividendenbereinigt):
  - Kern (Watchlist + Index, ETFs, Hebel-ETFs, Waehrung, siehe KERN_EXTRA):
      1m  Dienstag bis Freitag ab dem Tag der letzten Kerze, sonst alles, was Yahoo hat (rund 30 Tage)
      5m  immer die vollen 59 Tage
      1h  wie 1m, die vollen 729 Tage
      1d  ab 1990, dazu Splits und Dividenden
    So schliessen sich Luecken von selbst, solange der Sammler mindestens alle rund 25 Tage laeuft.
  - S&P-500-Mitglieder von heute und fruehere Mitglieder, solange Yahoo sie liefert: 1d ab 1990
  - S&P-500-Mitgliederliste und Aenderungen seit 1976 von Wikipedia (Tabelle `mitglieder`, je Abruf ein Stand)

Splits (gemessen 2026-12-27): Yahoo rechnet Tageskerzen immer auf den neuesten Stand um, Intraday-Kurse nur, wenn der
Split im angefragten Zeitraum lag, Intraday-Volumen nie. Deshalb:
  - 1d: Passen neue und gespeicherte Kerzen derselben Tage nicht zusammen, wird die ganze Historie des Titels neu geholt.
  - 1m, 5m, 1h: Umgerechnet wird erst beim Lesen (`lesen`), mit der Tabelle `splits` und der Spalte `geholt`: Bis zu diesem
    Zeitpunkt hat Yahoo Splits in die Kerze eingerechnet. Wer die Datenbank direkt mit SQL liest, bekommt das nicht.

Volumen (gemessen 2026-12-27): Bei aelteren Intraday-Kerzen meldet Yahoo stellenweise das aufgelaufene Tagesvolumen. Ein
mehr als dreimal so grosses Volumen ersetzt deshalb kein vorhandenes. Kam schon der erste Abruf falsch an, bleibt die Spitze.

Was man nicht verwenden sollte (Fehlspitzen, falsche Eroeffnungen, ...): gemeinsam/wissen/kerzen-nicht-verwenden.csv
Nicht frei abrufbar: Geld/Brief-Spannen (bid/ask) und die Kosten bei Trading 212, aeltere 1m-Kerzen
(Alpaca-Schluessel noetig), Kurse von Titeln, die nicht mehr existieren.
Kein Broker, keine Orders, kein .env.
"""
from __future__ import annotations

import io
import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sim import marketdata as md

ROOT = Path(__file__).resolve().parents[2]
PAUSE_S = 2.0
STUECK = 25                      # Titel je Yahoo-Abruf
ANFANG = datetime(1990, 1, 1, tzinfo=timezone.utc)
WIKI = "https://en.wikipedia.org/wiki/"
WIKI_SEITEN = {"aktuell": ("List_of_S%26P_500_companies", "constituents"),          # (Seite, id der Tabelle)
               "aenderungen": ("Historical_components_of_the_S%26P_500", "changes")}

# Index, Index-ETFs (USD und EUR/UCITS), Hebel-ETFs (fuer spaetere Hebel-Fragen), Volatilitaet, Waehrung
KERN_EXTRA = ["^GSPC", "^NDX", "^SP500TR", "^VIX", "^GDAXI", "SPY", "QQQ", "IWM",
              "SXR8.DE", "SXRV.DE", "EUNL.DE", "CSPX.L", "CNDX.L",
              "SSO", "QLD", "TQQQ", "UPRO", "LQQ.PA", "CL2.PA",
              "EURUSD=X"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS kerzen(
  symbol TEXT NOT NULL, intervall TEXT NOT NULL, quelle TEXT NOT NULL, ts INTEGER NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL, geholt INTEGER,
  PRIMARY KEY(symbol, intervall, quelle, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS splits(symbol TEXT NOT NULL, tag INTEGER NOT NULL, faktor REAL NOT NULL, PRIMARY KEY(symbol, tag));
CREATE TABLE IF NOT EXISTS dividenden(symbol TEXT NOT NULL, tag INTEGER NOT NULL, betrag REAL NOT NULL, PRIMARY KEY(symbol, tag));
CREATE TABLE IF NOT EXISTS mitglieder(
  stand TEXT NOT NULL, art TEXT NOT NULL, inhalt TEXT NOT NULL, PRIMARY KEY(stand, art)
);
CREATE TABLE IF NOT EXISTS laeufe(
  id INTEGER PRIMARY KEY AUTOINCREMENT, start TEXT, ende TEXT, kerzen INTEGER, fehler TEXT
);
"""
SEKUNDEN = {"1m": 60, "5m": 300, "1h": 3600, "1d": 86400}
GRENZE_TAGE = {"1m": 29, "5m": 59, "1h": 729}                 # so weit zurueck liefert Yahoo
STUECK_TAGE = {"1m": 7, "5m": 60, "1h": 730}                  # so viele Tage gehen in einem Abruf


def db_pfad() -> Path:
    return Path(os.environ.get("KERZEN_DB") or ROOT / "data" / "kerzen" / "kerzen.db")


def verbindung(db: Path | None = None) -> sqlite3.Connection:
    """Zum Schreiben. Legt die Datenbank an, wenn es sie noch nicht gibt."""
    p = Path(db or db_pfad())
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=60)
    con.executescript(SCHEMA)
    return con


def _nur_lesen(db: Path | None = None) -> sqlite3.Connection:
    """Zum Lesen. Fehlt die Datenbank, gibt es einen Fehler statt einer neuen leeren Datei."""
    p = Path(db or db_pfad()).resolve()
    if not p.exists():
        raise FileNotFoundError(f"Kein Kerzen-Archiv unter {p}. Den Pfad in der Umgebungsvariable KERZEN_DB angeben.")
    return sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, timeout=60)


def log(msg: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


# ---------------------------------------------------------------- Speichern

def _sekunden(index) -> np.ndarray:
    """Zeitstempel in Unix-Sekunden UTC (Tageskerzen: Datum 00:00 UTC)."""
    idx = pd.DatetimeIndex(index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    return idx.as_unit("ns").asi8 // 10**9


def speichern(con, symbol: str, intervall: str, df: pd.DataFrame, quelle: str = "yahoo",
              jetzt: datetime | None = None, stand: datetime | None = None) -> int:
    """Fertige Kerzen speichern. Eine vorhandene Kerze wird ersetzt. Ihr Volumen aber nie durch 0 (Yahoo meldet manchmal 0)
    und intraday nie durch mehr als das Dreifache (aufgelaufenes Tagesvolumen, siehe Modultext).
    `stand`: Ende des angefragten Zeitraums, wenn es vor `jetzt` liegt. Nur bis dahin hat Yahoo Splits eingerechnet."""
    if df is None or df.empty:
        return 0
    jetzt = jetzt or datetime.now(timezone.utc)
    ts = _sekunden(df.index)
    if intervall != "1d":
        fertig = ts + SEKUNDEN[intervall] <= int(jetzt.timestamp())
    else:
        fertig = ts < int(pd.Timestamp(jetzt).tz_convert("UTC").normalize().timestamp())   # heute: noch offen
    geholt = int(min(stand or jetzt, jetzt).timestamp())
    rows = [(symbol, intervall, quelle, int(t), float(r.open), float(r.high), float(r.low), float(r.close),
             float(r.volume) if r.volume == r.volume else 0.0, geholt)
            for t, ok, r in zip(ts, fertig, df[["open", "high", "low", "close", "volume"]].itertuples(index=False))
            if ok]
    con.executemany("INSERT INTO kerzen VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET open=excluded.open, "
                    "high=excluded.high, low=excluded.low, close=excluded.close, geholt=excluded.geholt, "
                    "volume=CASE WHEN excluded.volume>0 AND (excluded.intervall='1d' OR volume<=0 OR excluded.volume<=3*volume) "
                    "THEN excluded.volume ELSE volume END", rows)
    con.commit()
    return len(rows)


def basis_passt(con, symbol: str, neu: pd.DataFrame) -> bool:
    """1d vor dem Speichern: Stimmen neue und gespeicherte Kerzen derselben Tage ueberein? Wenn nicht, gab es einen Split
    oder eine Abspaltung. Dann muss die ganze Historie neu geholt werden, sonst entsteht ein kuenstlicher Kurssprung."""
    ts = _sekunden(neu.index)
    alt = dict(con.execute("SELECT ts, close FROM kerzen WHERE symbol=? AND intervall='1d' AND quelle='yahoo' AND ts>=?",
                           (symbol, int(ts.min()))))
    v = [c / alt[int(t)] for t, c in zip(ts, neu["close"]) if alt.get(int(t))]
    return not v or abs(float(np.median(v)) - 1) < 0.003


# ---------------------------------------------------------------- Lesen

def auf_1d_basis(df: pd.DataFrame, geholt: pd.Series, tage: pd.DataFrame, splits: list[tuple]) -> pd.DataFrame:
    """Intraday-Kerzen auf die Kursbasis der Tageskerzen bringen (Grund: siehe Modultext, "Splits").

    `geholt` sagt je Kerze, bis wann Yahoo Splits schon eingerechnet hatte. Alle spaeteren Splits fehlen ihr sicher noch.
    Sicherheitsnetz fuer grosse Splits: Liegt eine Kerze danach immer noch um den vollen Faktor neben der Tageskerze, wird er
    auch herausgerechnet (Stunden-Kerzen vom Dezember 2026, damals in Stuecken geholt; Yahoo traegt einen Split zu spaet ein)."""
    df = df.copy()
    tag = df.index.tz_convert("UTC").tz_localize(None).normalize()
    stand = pd.to_datetime(geholt.to_numpy(), unit="s")
    eins = pd.Series(1.0, index=df.index)
    alle, fehlt, zusatz, k = eins.copy(), eins.copy(), eins.copy(), eins.copy()
    for t, faktor in splits:
        vor = tag < pd.Timestamp(t, unit="s")                 # Kerzen vor dem Split
        alle[vor] *= faktor
        fehlt[vor & (stand <= pd.Timestamp(t, unit="s"))] *= faktor      # Ende genau am Split-Tag: Yahoo zaehlt ihn nicht mit
    if (alle == 1.0).all():
        return df
    mass = df["close"] / fehlt / tage["close"].reindex(tag, method="ffill").to_numpy()       # 1 = gleiche Basis wie die Tageskerze
    abstand = np.log(mass).abs()
    for t, faktor in sorted(splits, reverse=True):            # juengster zuerst, nur grosse Splits
        if 0.67 < faktor < 1.5:
            continue
        m = (tag < pd.Timestamp(t, unit="s")) & (stand > pd.Timestamp(t, unit="s"))
        k[m] *= faktor
        naeher = m & (np.log(mass / k).abs() < abstand)
        zusatz[naeher], abstand[naeher] = k[naeher], np.log(mass / k).abs()[naeher]
    preise = ["open", "high", "low", "close"]
    df[preise] = df[preise].div(fehlt * zusatz, axis=0)
    df["volume"] *= alle
    return df


def lesen(symbols, intervall: str, von: str | None = None, bis: str | None = None, quelle: str = "yahoo",
          db: Path | None = None) -> dict[str, pd.DataFrame]:
    """Kerzen aus dem Archiv, Splits umgerechnet. symbols=None: alle Titel. Tageskerzen: Index = Datum, sonst Startzeit in ET."""
    syms = list(symbols) if symbols is not None else None
    con = _nur_lesen(db)
    try:
        if syms == []:
            return {}
        q, a = "SELECT symbol, ts, open, high, low, close, volume, geholt FROM kerzen WHERE intervall=? AND quelle=?", [intervall, quelle]
        if von:
            q += " AND ts>=?"; a.append(int(pd.Timestamp(von, tz="UTC").timestamp()))
        if bis:
            q += " AND ts<?"; a.append(int(pd.Timestamp(bis, tz="UTC").timestamp()))
        if syms:
            q += f" AND symbol IN ({','.join('?' * len(syms))})"; a += syms
        raw = pd.read_sql(q + " ORDER BY symbol, ts", con, params=a)
        splits: dict[str, list] = {}
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='splits'").fetchone():
            for s, t, f in con.execute("SELECT symbol, tag, faktor FROM splits"):
                splits.setdefault(s, []).append((t, f))
    finally:
        con.close()
    out, geholt = {}, {}
    for s, k in raw.groupby("symbol"):
        idx = pd.to_datetime(k["ts"], unit="s", utc=True)
        geholt[s] = k["geholt"]
        k = k[["open", "high", "low", "close", "volume"]].set_axis(idx).astype(float)
        k.index = k.index.tz_convert(None).normalize() if intervall == "1d" else k.index.tz_convert(md.ET)
        out[s] = k
    betroffen = [s for s in out if s in splits] if intervall != "1d" else []
    if betroffen:
        tage = lesen(betroffen, "1d", db=db)                  # Massstab sind immer die Yahoo-Tageskerzen
        for s in betroffen:
            if s in tage:
                out[s] = auf_1d_basis(out[s], geholt[s], tage[s], splits[s])
    return out


def dividenden(symbol: str, db: Path | None = None) -> pd.Series:
    """Ausschuettungen je Ex-Tag in der heutigen Kursbasis (auch Sonderausschuettungen)."""
    con = _nur_lesen(db)
    try:
        z = con.execute("SELECT tag, betrag FROM dividenden WHERE symbol=? ORDER BY tag", (symbol,)).fetchall()
    finally:
        con.close()
    return pd.Series([b for _, b in z], index=pd.to_datetime([t for t, _ in z], unit="s"), dtype=float)


# ---------------------------------------------------------------- Holen

def _letzte(con, intervall: str, symbols: list[str]) -> dict[str, int]:
    """Letzte gespeicherte Kerze je Titel (Titel ohne Kerzen fehlen)."""
    q = (f"SELECT symbol, MAX(ts) FROM kerzen WHERE intervall=? AND quelle='yahoo' "
         f"AND symbol IN ({','.join('?' * len(symbols))}) GROUP BY symbol")
    return dict(con.execute(q, [intervall, *symbols]).fetchall())


def _yahoo(symbols: list[str], intervall: str, start: datetime, ende: datetime) -> tuple[dict, list, list]:
    """Ein Abruf. Rueckgabe: Kurse je Titel, dazu (nur 1d) Splits und Dividenden als (Titel, Tag, Wert)."""
    import yfinance as yf
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # fehlende Titel melden wir selbst, ohne hundert Zeilen im Protokoll
    time.sleep(PAUSE_S)
    roh = yf.download(symbols, start=start, end=ende, interval=intervall, group_by="ticker", auto_adjust=False,
                      actions=intervall == "1d", progress=False, threads=True, prepost=False)
    splits, div = [], []
    for s in symbols if intervall == "1d" else []:
        for spalte, liste in (("Stock Splits", splits), ("Dividends", div)):
            if (s, spalte) in roh.columns:
                liste += [(s, int(pd.Timestamp(t).tz_localize(None).normalize().timestamp()), float(w))
                          for t, w in roh[s][spalte].items() if w and w == w]
    return md._split(roh, symbols), splits, div


def abschnitte(start: datetime, ende: datetime, tage: int) -> list[tuple[datetime, datetime]]:
    """Zeitraum in Stuecke von hoechstens `tage` Tagen (Yahoo: 1m nur 8 Tage je Abruf)."""
    out, a = [], start
    while a < ende:
        b = min(a + timedelta(days=tage), ende)
        out.append((a, b))
        a = b
    return out


def _gruppen(con, symbols: list[str], intervall: str) -> list[tuple[list[str], int | None]]:
    """Titel zu Abrufen buendeln. Neue Titel und Titel mit altem Stand kommen in eigene Gruppen, sonst ziehen sie
    alle anderen auf ihr altes Datum zurueck. Rueckgabe: (Titel, letzte Kerze oder None)."""
    gruppen = []
    for i in range(0, len(symbols), STUECK):
        teil = symbols[i:i + STUECK]
        lz = _letzte(con, intervall, teil)
        frisch = [s for s in teil if s in lz and lz[s] >= max(lz.values()) - 5 * 86400]
        alt = [s for s in teil if s in lz and s not in frisch]
        neu = [s for s in teil if s not in lz]
        gruppen += [(namen, min(lz[s] for s in namen)) for namen in (frisch, alt) if namen]
        if neu:
            gruppen.append((neu, None))                      # neue Titel: voller Abruf
    return gruppen


def hole_intervall(con, symbols: list[str], intervall: str, fehler: list[str],
                   jetzt: datetime | None = None, zurueck: int = 10) -> int:
    """Ein Intervall fuer alle Titel. `zurueck`: Ueberlappung in Tagen bei 1d (Kern: 800, damit die Split-Liste alle
    Intraday-Kerzen abdeckt). Faellt ein Stueck aus, wird dahinter nichts gespeichert: Der naechste Lauf beginnt wieder an
    der letzten Kerze und schliesst die Luecke."""
    jetzt = jetzt or datetime.now(timezone.utc)
    n = 0
    for teil, letzte in _gruppen(con, symbols, intervall):
        try:
            if intervall == "1d":
                a = ANFANG if letzte is None else max(ANFANG, datetime.fromtimestamp(letzte, timezone.utc) - timedelta(days=zurueck))
                stuecke = [(a, jetzt + timedelta(days=1))]
            else:
                # Immer um Mitternacht UTC anfangen: Beginnt ein Abruf mitten im Handel, meldet Yahoo fuer die erste Kerze Volumen 0
                a = (jetzt - timedelta(days=GRENZE_TAGE[intervall])).replace(hour=0, minute=0, second=0, microsecond=0)
                if letzte is not None:
                    letzter_tag = datetime.fromtimestamp(letzte - letzte % 86400, timezone.utc)
                    if letzter_tag < a - timedelta(days=1):
                        fehler.append(f"{intervall} {teil[0]}..: Luecke vom {letzter_tag:%Y-%m-%d} bis {a:%Y-%m-%d}, so weit reicht Yahoo nicht zurueck")
                    # Samstag bis Montag: alles, das schliesst Loecher. Montag gehoert dazu, falls der PC am Wochenende aus war.
                    if intervall != "5m" and jetzt.weekday() in (1, 2, 3, 4):
                        a = max(a, letzter_tag)
                stuecke = abschnitte(a, jetzt, STUECK_TAGE[intervall])
            offen = set(teil)                                # Titel ohne Luecke in diesem Lauf
            for a, b in stuecke:
                try:
                    data, splits, div = _yahoo(teil, intervall, a, b)
                except Exception as e:
                    fehler.append(f"{intervall} {teil[0]}.. {a:%Y-%m-%d}: {str(e)[:120]}")
                    break
                fehlt = offen - set(data)
                # Yahoo meldet Ausfaelle nicht als Fehler, der Titel fehlt einfach. Nur ein kurzes letztes Stueck darf
                # leer sein (Wochenende); dahinter kommt nichts mehr, es kann also keine Luecke entstehen.
                if fehlt and not (len(stuecke) > 1 and b - a <= timedelta(days=4)):
                    fehler.append(f"{intervall} {a:%Y-%m-%d}: keine Kurse fuer {', '.join(sorted(fehlt))}")
                    offen -= fehlt
                bruch = [s for s, k in data.items() if intervall == "1d" and letzte is not None and not basis_passt(con, s, k)]
                if bruch:
                    log(f"  Split oder Abspaltung erkannt, Historie neu: {', '.join(bruch)}")
                    historie, splits2, div2 = _yahoo(bruch, "1d", ANFANG, b)
                    splits, div = splits + splits2, div + div2
                    for s in bruch:
                        if s in historie:
                            data[s] = historie[s]
                        else:                                # nichts speichern, der naechste Lauf versucht es neu
                            offen.discard(s)
                            fehler.append(f"1d {s}: Split erkannt, Historie nicht geladen")
                con.executemany("INSERT OR REPLACE INTO splits VALUES (?,?,?)", [z for z in splits if z[0] in offen])
                con.executemany("INSERT OR REPLACE INTO dividenden VALUES (?,?,?)", [z for z in div if z[0] in offen])
                for s, k in data.items():
                    if s in offen:
                        if s in bruch and (rest := _rest_umrechnen(con, s, k)):
                            fehler.append(f"1d {s}: {rest} Tage fehlen in der neuen Historie, aus der alten umgerechnet")
                        n += speichern(con, s, intervall, k, "yahoo", jetzt, stand=b)
                con.commit()
        except Exception as e:
            fehler.append(f"{intervall} {teil[0]}..: {str(e)[:150]}")
            log(f"  Fehler {intervall} {teil[0]}..: {e}")
    log(f"  {intervall}: {n} Kerzen gespeichert ({len(symbols)} Titel)")
    return n


def _rest_umrechnen(con, symbol: str, historie: pd.DataFrame) -> int:
    """Nach einem Split: Tage, die Yahoo in der neuen Historie auslaesst, stehen noch auf der alten Kursbasis. Sie werden mit
    dem Verhaeltnis der gemeinsamen Tage umgerechnet. Rueckgabe: Zahl dieser Tage."""
    alt = dict(con.execute("SELECT ts, close FROM kerzen WHERE symbol=? AND intervall='1d' AND quelle='yahoo'", (symbol,)))
    neu = dict(zip(_sekunden(historie.index).tolist(), historie["close"]))
    rest, gemeinsam = sorted(set(alt) - set(neu)), [neu[t] / alt[t] for t in alt if t in neu and alt[t]]
    if rest and gemeinsam:
        v = float(np.median(gemeinsam))
        con.executemany("UPDATE kerzen SET open=open*?, high=high*?, low=low*?, close=close*?, volume=volume/? "
                        "WHERE symbol=? AND intervall='1d' AND quelle='yahoo' AND ts=?", [(v, v, v, v, v, symbol, t) for t in rest])
    return len(rest)


def _seite(url: str) -> str:
    import httpx
    r = httpx.get(url, headers={"User-Agent": "kerzen-archiv/1.0"}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def sp500_mitglieder(con, fehler: list[str], jetzt: datetime | None = None) -> list[str]:
    """Aktuelle S&P-500-Liste und alle Aenderungen seit 1976 von Wikipedia speichern. Gibt die heutigen Yahoo-Symbole zurueck."""
    stand = (jetzt or datetime.now(timezone.utc)).date().isoformat()
    syms: list[str] = []
    for art, (seite, tabelle) in WIKI_SEITEN.items():
        try:
            t = pd.read_html(io.StringIO(_seite(WIKI + seite)), attrs={"id": tabelle})[0]
        except Exception as e:                               # nicht erreichbar oder Tabelle umgezogen
            fehler.append(f"wikipedia {art}: {str(e)[:150]}")
            log(f"  Wikipedia ({art}) nicht lesbar: {e}")
            continue
        t.columns = [" | ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns]
        con.execute("INSERT OR REPLACE INTO mitglieder VALUES (?,?,?)", (stand, art, t.to_json(orient="records")))
        if art == "aktuell":
            syms = [str(s).replace(".", "-") for s in t.iloc[:, 0].tolist()]
        log(f"  S&P 500 {art}: {len(t)} Zeilen")
    con.commit()
    return syms


def _voriger_lauf(con) -> datetime | None:
    start = con.execute("SELECT MAX(start) FROM laeufe").fetchone()[0]
    return datetime.fromisoformat(start) if start else None


def _fruehere(con, jetzt: datetime) -> list[str]:
    """Titel mit Tageskerzen im Archiv, die Yahoo zuletzt noch geliefert hat (z. B. S&P-500-Abgaenge). Gemessen wird am vorigen
    Lauf, nicht an heute: Sonst fielen sie nach 30 Tagen Pause des Sammlers alle heraus."""
    grenze = int(((_voriger_lauf(con) or jetzt) - timedelta(days=30)).timestamp())
    return [s for s, in con.execute("SELECT symbol FROM kerzen WHERE intervall='1d' AND quelle='yahoo' "
                                    "GROUP BY symbol HAVING MAX(ts)>=? ORDER BY symbol", (grenze,))]


def holen(db: Path | None = None, voll: bool = False, jetzt: datetime | None = None) -> dict:
    t0 = jetzt or datetime.now(timezone.utc)
    con = verbindung(db)
    fehler: list[str] = []
    vorher = _voriger_lauf(con)
    voll = voll or vorher is None or (vorher.year, vorher.month) != (t0.year, t0.month)       # erster Lauf im Monat
    kern = list(dict.fromkeys(md.us_universe() + KERN_EXTRA))
    log(f"Kerzen-Archiv {db or db_pfad()}: Kern {len(kern)} Titel{', volle Tageshistorie' if voll else ''}")
    n = 0
    alles = 20000                                            # Tage zurueck: reicht bis vor 1990
    for iv in ("1m", "5m", "1h", "1d"):
        n += hole_intervall(con, kern, iv, fehler, jetzt, alles if voll else 800)
    weitere = [s for s in dict.fromkeys(sp500_mitglieder(con, fehler, jetzt) + _fruehere(con, t0)) if s not in kern]
    if weitere:
        n += hole_intervall(con, weitere, "1d", fehler, jetzt, alles if voll else 10)
    con.execute("INSERT INTO laeufe(start, ende, kerzen, fehler) VALUES (?,?,?,?)",
                (t0.isoformat(timespec="seconds"), datetime.now(timezone.utc).isoformat(timespec="seconds"), n,
                 json.dumps(fehler, ensure_ascii=False)))
    con.commit()
    out = dict(kerzen_neu=n, fehler=fehler, bestand=bestand(con))
    con.close()
    return out


def bestand(con=None) -> dict:
    eigen = con is None
    con = con or _nur_lesen()
    rows = con.execute("SELECT intervall, quelle, COUNT(DISTINCT symbol), COUNT(*), MIN(ts), MAX(ts) FROM kerzen "
                       "GROUP BY intervall, quelle").fetchall()
    letzter = con.execute("SELECT start, kerzen, fehler FROM laeufe ORDER BY id DESC LIMIT 1").fetchone()
    if eigen:
        con.close()
    out = {f"{iv}/{q}": dict(titel=ns, kerzen=n, von=str(datetime.fromtimestamp(a, timezone.utc))[:16],
                             bis=str(datetime.fromtimestamp(b, timezone.utc))[:16])
           for iv, q, ns, n, a, b in rows}
    if letzter:
        out["letzter_lauf"] = dict(start=letzter[0], kerzen=letzter[1], fehler=json.loads(letzter[2] or "[]"))
    return out
