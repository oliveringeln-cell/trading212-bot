"""Woher das Zeugnis seine Zahlen hat: Ordner des Bots, Übungskonto, Yahoo, US-Notenbank. Hier wird nur gelesen, nie geschrieben."""
from __future__ import annotations

import io
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from sim.etf_papier import BERLIN
from sim.marketdata import is_trading_day
from sim.zielgewichte import NASDAQ, NASDAQ_ETF

UEBUNG = "https://demo.trading212.com/api/v0"      # die einzige Adresse, die dieses Werkzeug bei Trading 212 abfragt
PAUSE = 6.0                                        # Sekunden zwischen zwei Abrufen: Der laufende Bot benutzt denselben Schlüssel
_zuletzt = [-1e9]
# Diese Meldungen sind Alltag, jede andere nennt eine Störung. Auch in einer normalen Tagesmeldung kann stehen, warum nicht gekauft wurde
ALLTAG = re.compile(r"(Kauf|Verkauf) \S+|Tagesmeldung, alles normal|.* (geklärt|nachgetragen)")
GRUND_IM_BERICHT = re.compile(r"^(Kein Kauf, weil|Gesperrt|Im Weg|Pausiert|Tagesverlust)", re.M)
AUSSERHALB = "außerhalb des Bots verkauft"         # so begründet der Bot die Kaufsperre, wenn ein Mensch seine Stücke verkauft hat


def zeit(text: str) -> datetime:
    """Zeitangabe aus Journal oder Historie als deutsche Zeit. Steht keine Zeitzone dabei, ist UTC gemeint."""
    z = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (z if z.tzinfo else z.replace(tzinfo=timezone.utc)).astimezone(BERLIN)


def bot_ordner(ordner: Path) -> dict:
    """Journal, Meldungen und Zustandsdateien des Bots. Das Journal wird so geöffnet, dass Schreiben unmöglich ist."""
    d = Path(ordner).resolve() / "data"
    if not (d / "journal.db").exists():
        raise SystemExit(f"ABBRUCH: In {d} liegt kein journal.db.")
    with closing(sqlite3.connect((d / "journal.db").as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        journal = [dict(z) for z in db.execute("select * from trades order by id")]

    def lies(name: str) -> str:                    # fehlt eine Datei, gab es nichts zu vermerken
        return (d / name).read_text(encoding="utf-8-sig", errors="replace") if (d / name).exists() else ""

    meldungen = []
    for z in lies("notifications.jsonl").splitlines():
        try:
            m = json.loads(z)
        except ValueError:
            continue                               # halbe letzte Zeile: Der Bot schreibt gerade
        titel = re.sub(r"\d[\d.,]*", "–", m["title"].removeprefix("Trading212-Bot: "))          # Überschriften werden veröffentlicht, also ohne Zahlen
        meldungen.append(dict(zeit=datetime.fromtimestamp(m["ts"], BERLIN), titel=titel, text=m["message"],
                              stoerung=not ALLTAG.fullmatch(titel) or bool(titel.startswith("Tages") and GRUND_IM_BERICHT.search(m["message"]))))
    zettel = [(datetime.strptime(z[0], "%d.%m.%Y" if "." in z[0] else "%Y-%m-%d").date(), z[1].lower(), bool(re.match(r"ja\b", z[2], re.I)))
              for z in ([t.strip() for t in zeile.split(";" if ";" in zeile else ",")] for zeile in lies("stoerungen.csv").splitlines())
              if len(z) > 2 and z[0][:1].isdigit()]
    modus, guard, eigene = (json.loads(lies(name) or "{}") for name in ("etf_modus.json", "equity_guard.json", "eigene_bestaende.json"))
    # Die Kaufsperre gilt, solange die Datei da ist, egal was darin steht. Ausnahme: ein Mensch hat "gesperrt": false eingetragen
    sperre = (d / "order_unklar.json").exists() and not re.search(r'"gesperrt":\s*false', lies("order_unklar.json"))
    # Nach dem Verkauf eines Menschen gehört sie dazu: Sie wartet dann nur noch auf die Freigabe, wie der Fahrplan sie am nächsten Morgen gibt
    try:
        info = json.loads(lies("order_unklar.json"))
        freigabe_fehlt = sperre and info.get("art") == "etf" and AUSSERHALB in str(info.get("grund"))
    except (ValueError, AttributeError):           # keine Datei, oder es steht nichts Lesbares darin
        freigabe_fehlt = False
    return dict(journal=journal, meldungen=meldungen, zettel=zettel, modus=modus, guard=guard, eigene=eigene, sperre=sperre, freigabe_fehlt=freigabe_fehlt)


def hole(adresse: str, auth: tuple[str, str]):
    """Ein Abruf (GET). Einen anderen Befehl und eine andere Adresse kennt dieses Werkzeug nicht."""
    if not adresse.startswith(UEBUNG + "/"):
        raise SystemExit("ABBRUCH: Abgefragt wird nur das Übungskonto.")
    import httpx
    for _ in range(5):
        time.sleep(max(0.0, _zuletzt[0] + PAUSE - time.monotonic()))
        try:
            antwort = httpx.get(adresse, auth=auth, timeout=30, follow_redirects=False)
            _zuletzt[0] = time.monotonic()
            if antwort.status_code != 429:
                return antwort.raise_for_status().json()
        except (httpx.HTTPError, ValueError) as e:
            raise SystemExit(f"ABBRUCH: Der Abruf bei Trading 212 ging schief ({e}).")
        wieder_frei = float(antwort.headers.get("x-ratelimit-reset") or 0) - time.time()
        time.sleep(min(max(wieder_frei, PAUSE), 60))
    raise SystemExit("ABBRUCH: Trading 212 meldet immer wieder „zu viele Abrufe“. Bitte später noch einmal.")


def uebungskonto(datei: Path) -> dict:
    """Ausgeführte Orders, Depot und offene Orders. Steht in der Datei nicht eindeutig das Übungskonto, ist hier Schluss."""
    text = Path(datei).read_text(encoding="utf-8-sig")
    paare = [(k.strip(), v.strip().strip("\"'")) for k, _, v in (z.partition("=") for z in text.splitlines()) if not k.strip().startswith("#")]
    auth, umgebung = (dict(paare).get("T212_API_KEY"), dict(paare).get("T212_API_SECRET")), [v.lower() for k, v in paare if k == "T212_ENVIRONMENT"]
    if umgebung != ["practice"] or any("live.trading212" in v.lower() for _, v in paare) or not all(auth):
        raise SystemExit("ABBRUCH: Die Schlüsseldatei gehört nicht eindeutig zum Übungskonto (T212_ENVIRONMENT=practice), oder es fehlt "
                         "ein Schlüssel. Es wurde nichts abgefragt.")
    zeilen, frage, orders, depot = [], "limit=50", {}, {}
    while frage and len(zeilen) < 5000:
        seite = hole(f"{UEBUNG}/equity/history/orders?{frage}", auth)
        zeilen += seite["items"]
        weiter = seite.get("nextPagePath") or ""       # ein ganzer Pfad oder nur der Teil hinter dem Fragezeichen
        frage = weiter.partition("?")[2] or weiter
    for o, f in ((z["order"], z.get("fill") or {}) for z in zeilen):
        if f.get("quantity") and f.get("type", "TRADE") == "TRADE":    # nicht ausgeführte Orders haben kein „fill“
            neu = dict(nr=str(o["id"]), bot=o.get("initiatedFrom") == "API", zeit=zeit(o["createdAt"]), fertig=zeit(f["filledAt"]), menge=0.0, wert=0.0,
                       ticker=o["ticker"], bestellt=abs(o.get("quantity") or 0.0))
            x = orders.setdefault(o["id"], neu)                        # in mehreren Teilen ausgeführt: je Teil eine Zeile
            x.update(menge=x["menge"] + f["quantity"], wert=x["wert"] + f["quantity"] * f["price"], fertig=max(x["fertig"], neu["fertig"]))
    for x in orders.values():                                          # Verkäufe stehen in der Historie mit Minus
        x.update(kurs=x["wert"] / x["menge"], seite="Kauf" if x["menge"] > 0 else "Verkauf", menge=abs(x["menge"]))
    for p in hole(f"{UEBUNG}/equity/positions", auth):                 # nicht /equity/portfolio, das braucht der Bot selbst
        titel = p.get("ticker") or p["instrument"]["ticker"]
        depot[titel] = depot.get(titel, 0.0) + p["quantity"]
    erstellt = [zeit(z["order"]["createdAt"]) for z in zeilen]
    return dict(orders=sorted(orders.values(), key=lambda o: o["zeit"]), depot=depot, offen=hole(f"{UEBUNG}/equity/orders", auth),
                gesehen=len(erstellt), neueste_zuerst=erstellt == sorted(erstellt, reverse=True))


def yahoo(ab: date) -> dict:
    """Kurse von Yahoo, wie bei den anderen Werkzeugen in sim/. 5-Minuten-Kerzen gibt es nur für die letzten 60 Tage."""
    from sim.marketdata import download
    tage = download([NASDAQ, NASDAQ_ETF], "1d", start=str(ab - timedelta(days=400)), min_interval=5)
    minuten = download([NASDAQ_ETF], "5m", period="60d", min_interval=5)[NASDAQ_ETF]
    return dict(ndx=tage[NASDAQ]["close"], ndx_notenbank=notenbank(ab), tage=tage[NASDAQ_ETF], minuten=minuten.tz_convert(BERLIN))


def notenbank(ab: date) -> pd.Series | None:
    """Die Schlusskurse des Nasdaq-100 noch einmal, von der US-Notenbank (Datenbank FRED, ohne Anmeldung, nur für private Zwecke). Sie bekommt
    sie direkt von der Nasdaq. None = gerade nicht zu haben, dann vergleicht das Zeugnis nur mit Yahoo."""
    import httpx
    try:
        antwort = httpx.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": "NASDAQ100", "cosd": str(ab - timedelta(days=400))}, timeout=30)
        tabelle = pd.read_csv(io.StringIO(antwort.raise_for_status().text))
        tage, kurse = pd.to_datetime(tabelle.iloc[:, 0], format="%Y-%m-%d"), pd.to_numeric(tabelle.iloc[:, 1], errors="coerce")
    except (httpx.HTTPError, ValueError, IndexError) as e:
        print(f"Die US-Notenbank ist gerade nicht zu erreichen, verglichen wird nur mit Yahoo ({type(e).__name__}).")
        return None
    reihe = pd.Series(kurse.to_numpy(), index=pd.DatetimeIndex(tage)).dropna()
    reihe = reihe[reihe.index.notna()].sort_index()
    return reihe[[is_trading_day(t.date()) for t in reihe.index]]      # an Feiertagen steht dort meist nichts, Karfreitag 2019 aber doch ein Kurs
