"""Tests für den ETF-Modus im Replay (sim/replay/). Künstliche Kurse, keine Datenbank, kein Netz, kein Broker.
Start:  python tests/test_replay_etf.py   (aus dem Projektordner, rund 1 Minute)

Gebraucht wird ein Bot, der den ETF-Modus kennt. Gesucht wird er in dieser Reihenfolge: Umgebungsvariable REPLAY_ETF_APP
(Ordner), dieses Repo, Git-Branch origin/oliver/restfehler. Gibt es keinen, prüft der Test nur Börse, Broker und Rechnung."""
import datetime as dt
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from email.utils import parsedate_to_datetime
from types import SimpleNamespace

ORDNER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ORDNER))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

import httpx
import numpy as np
import pandas as pd

from sim.etf_papier import rechnen, xetra_offen
from sim.replay import __main__ as cli, stoerungen_etf, umgebung, vergleich_etf
from sim.replay.broker import BASIS_URL, ETF, Broker
from sim.replay.kurse import BERLIN, NOTENBANK, Kurse, XetraKalender, erzeuge_verlauf
from sim.replay.lauf import Plan, Replay, zeitfenster_etf
from sim.replay.pruefer_etf import REGELN_ETF
from sim.replay.uhr import Uhr
from sim.replay.zukunft import orders_bis
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, H1Bremse

T_START = time.time()
TMP = pathlib.Path(tempfile.mkdtemp(prefix="replay_etf_test_")).resolve()
TK, VON, BIS = ETF["t212_ticker"], "2025-02-03", "2025-02-28"


def berlin(tag: str, stunde: int, minute: int = 0, sekunde: int = 0) -> float:
    return dt.datetime.combine(dt.date.fromisoformat(tag), dt.time(stunde, minute, sekunde), BERLIN).timestamp()


def tag_nr(tag: str) -> int:
    return dt.date.fromisoformat(tag).toordinal()


# ------------------------------------------------------------------ 1 Xetra
K = XetraKalender(tag_nr(t) for t in ("2024-12-23", "2024-12-27", "2024-12-30", "2025-01-02", "2026-12-30"))
assert K.sitzung(berlin("2024-12-23", 9)) == (berlin("2024-12-23", 9), berlin("2024-12-23", 17, 30))
assert K.sitzung(berlin("2024-12-24", 11)) is None and K.sitzung(berlin("2024-12-23", 17, 30)) is None      # Heiligabend, nach Schluss
assert K.zu[tag_nr("2024-12-30")] == berlin("2024-12-30", 14) and K.zu[tag_nr("2024-12-27")] == berlin("2024-12-27", 17, 30)
K.streiche(tag_nr("2024-12-27"))                                                  # Störung: Börse bleibt an dem Tag zu
assert K.sitzung(berlin("2024-12-27", 11)) is None and [K.stelle[t] for t in K.tage] == [0, 1, 2, 3] and len(K.index) == 4
f = zeitfenster_etf(dt.date(2024, 12, 23), dt.date(2024, 12, 29), {"2024-12-27"})  # Mo bis Fr wach, außer an Tagen ohne Kurse
assert [dt.datetime.fromtimestamp(a, BERLIN).strftime("%d %H:%M") for a, _ in f] == ["23 08:50", "24 08:50", "25 08:50", "26 08:50"]
for i in range(200):                                                              # der Verlauf trifft die Tageskerze auch an Xetra exakt
    rng = np.random.default_rng(i)
    o, c = 100 * np.exp(rng.normal(0, 0.01, 2))
    h, l = max(o, c) * (1 + abs(rng.normal(0, 0.005))), min(o, c) * (1 - abs(rng.normal(0, 0.005)))
    p = erzeuge_verlauf(o, h, l, c, 102, rng, xetra=True)
    assert p.shape == (102, 4) and (p[0, 0], p[-1, 3], p.max(), p.min()) == (o, c, h, l), i
weg = np.array([np.abs(np.diff(erzeuge_verlauf(100, 101, 99, 100, 102, np.random.default_rng(i), xetra=True)[:, 3])) for i in range(300)]).mean(axis=0)
assert weg[77:83].mean() > 2 * weg[20:60].mean()                                  # zur US-Eröffnung um 15:30 Uhr ist am meisten los
print("OK 1: Xetra: Handelszeiten, halber Tag am 30.12., Tagesverlauf mit dem Tagesgang der deutschen Börse")

# ------------------------------------------------------------------ 2 Kurse und Broker
TAGE = ["2025-03-03", "2025-03-04", "2025-03-05"]


def klein(kerzen):
    """Drei Tage, ein ETF. kerzen: (Eröffnung, Hoch, Tief, Schluss) je Tag."""
    a = np.array([[tag_nr(t), *k, 1e5] for t, k in zip(TAGE, kerzen)], dtype=float)
    u = Uhr(berlin("2025-03-03", 10))
    k = Kurse(u, {NASDAQ: a.copy(), NASDAQ_ETF: a}, index=NASDAQ)
    return u, k, Broker(u, k, [ETF], kapital=1000.0, spanne_bp=10.0, rutscher_bp=0.0)


u, k, b = klein([(500, 510, 495, 505), (505, 520, 500, 515), (515, 515, 505, 510)])
# Yahoo hinkt bei Xetra 15 Minuten hinterher, beim Nasdaq nicht
x = k.fetch_candles(NASDAQ_ETF, "5m", "1d")
assert abs(x["close"].iloc[-1] - k.kurs(NASDAQ_ETF, u.jetzt - 900)) < 1e-9 and x.index[-1].hour == 9 and str(x.index.tz) == "Europe/Berlin"
k.schief[NASDAQ_ETF] = 0.9                                                        # Störung: Yahoo zeigt den Kurs von heute 10 % zu tief
assert abs(k.fetch_candles(NASDAQ_ETF, "5m", "1d")["close"].iloc[-1] - 0.9 * k.kurs(NASDAQ_ETF, u.jetzt - 900)) < 1e-9
k.schief.clear()
u.stelle(berlin("2025-03-03", 17, 40))
assert k.fetch_candles(NASDAQ_ETF, "1d", "1mo")["high"].iloc[-1] <= 510                      # 17:40 Uhr: Yahoo zeigt erst den Stand von 17:25 Uhr
k.fehlt[NASDAQ] = {dt.date(2025, 3, 3)}                                           # Störung: Dieser Schluss fehlt bei Yahoo
u.stelle(berlin("2025-03-05", 9, 15))
x = k.fetch_candles(NASDAQ, "1d", "2y")
assert [str(t.date()) for t in x.index] == ["2025-03-04"] and k.geliefert[NASDAQ][1] == dt.date(2025, 3, 4)
k.fehlt.clear()
for art, soll in {"null": 0, "zehnmal zu hoch": 5150, "der vom Vortag": 505}.items():      # Störung: unsinniger Schlusskurs
    k.unsinn[NASDAQ] = {dt.date(2025, 3, 4): art}
    assert k.fetch_candles(NASDAQ, "1d", "2y")["close"].iloc[-1] == soll and not k.ohne_schluss(NASDAQ), art
k.unsinn[NASDAQ] = {dt.date(2025, 3, 4): "leer"}                                  # zählt wie ein fehlender Tag
assert np.isnan(k.fetch_candles(NASDAQ, "1d", "2y")["close"].iloc[-1]) and k.geliefert[NASDAQ][1] == dt.date(2025, 3, 3)
assert k.ohne_schluss(NASDAQ) == {dt.date(2025, 3, 4)}
k.unsinn.clear()
assert k.fetch_candles(NASDAQ, "1d", "2y")["close"].iloc[-1] == 515               # die echten Kurse sind heil geblieben
# Zweite Quelle für den Nasdaq-100: die US-Notenbank, nachgebaut aus denselben Schlusskursen. Den von gestern zeigt sie ab 5:40 Uhr
u, k, b = klein([(500, 510, 495, 505), (505, 520, 500, 515), (515, 515, 505, 510)])
FED, gestern = next(iter(NOTENBANK)), dt.date(2025, 3, 4)
for minute, tage in ((39, ["2025-03-03"]), (41, ["2025-03-03", "2025-03-04"])):
    u.stelle(berlin("2025-03-05", 5, minute))
    x = k.fetch_candles(FED, "1d", "2y")
    assert x.index.equals(pd.DatetimeIndex(tage)) and x.index.tz is None, x
assert list(x["close"]) == list(k.fetch_candles(NASDAQ, "1d", "2y")["close"]) == [505, 515]
assert all(x[spalte].equals(x["close"]) for spalte in ("open", "high", "low")) and not x["volume"].any()
for quelle, andere in ((FED, NASDAQ), (NASDAQ, FED)):                              # Störungen treffen immer nur eine der beiden Quellen
    k.falsch, k.fehlt = {quelle: {gestern: 1.02}}, {}
    assert [round(k.fetch_candles(s, "1d", "2y")["close"].iloc[-1], 6) for s in (quelle, andere)] == [525.3, 515]
    k.falsch, k.fehlt = {}, {quelle: {gestern}}
    assert [len(k.fetch_candles(s, "1d", "2y")) for s in (quelle, andere)] == [1, 2]
# Euro ohne Umrechnung und Gebühr, halbe Spanne 5 Basispunkte, echte ISIN, fünf Nachkommastellen
u, k, b = klein([(500, 500, 500, 500)] * 3)
o = b.nimm_order("MARKET", TK, 1.23456)
u.sleep(5); b.bis(u.jetzt)
assert abs(b.bargeld - (1000 - 1.23456 * 500 * 1.0005)) < 1e-9 and b.pos[TK].menge == 1.23456 and o.fills[0].gebuehr == 0
assert b.instrumente[0]["isin"] == "IE00B53SZB19" and b.instrumente[0]["currencyCode"] == "EUR" and b.instrumente[0]["type"] == "ETF"
assert abs(b.eigenkapital(mitte=True) - (1000 - 1.23456 * 500 * 0.0005)) < 1e-9
assert b._verlauf({}, {})["items"][0]["fill"]["walletImpact"]["taxes"] == []      # keine Währungsgebühr in der Historie
zeiten = []
for b.uhr_versatz in (0.0, 60.0):                                                 # Störung: Die Uhr des Rechners geht eine Minute nach
    x = b._verlauf({}, {})["items"][0]
    zeiten.append([pd.Timestamp(z).timestamp() for z in (x["order"]["createdAt"], x["fill"]["filledAt"], b.order_json(o)["createdAt"])])
    kopf = b.http(httpx.Request("GET", BASIS_URL + "/equity/portfolio")).headers["date"]      # die Uhrzeit steht in jeder Antwort
    assert abs(parsedate_to_datetime(kopf).timestamp() - u.jetzt - b.uhr_versatz) < 2
assert np.allclose(np.diff(zeiten, axis=0), 60) and abs(zeiten[0][1] - o.fills[0].ts) < 0.002
# Zwei Teilausführungen: eine Zeile je Order oder je Teil (neueste zuerst). Verkäufe tragen ein Minus, wie am echten Konto gemessen
for vz in (1, -1):
    o = b.nimm_order("MARKET", TK, 0.5 * vz)
    o.teile = [(0.4, 2.0)]
    u.sleep(10); b.bis(u.jetzt)
    zeilen = {}
    for b.historie_je_teil in ("Summe", "Teil", ""):
        zeilen[b.historie_je_teil] = [(vz * x["order"]["filledQuantity"], vz * x["fill"]["quantity"]) for x in b._verlauf({}, {})["items"]
                                      if x["order"]["id"] == o.id]
    assert zeilen == {"": [(0.5, 0.5)], "Summe": [(0.5, 0.3), (0.5, 0.2)], "Teil": [(0.3, 0.3), (0.2, 0.2)]}, zeilen
x = [b._verlauf({}, {})["items"][i] for i in (0, 1)]                               # Verkauf und Kauf: genau die gemessenen Felder
assert all(set(z["order"]) == set("id ticker side type status strategy quantity filledQuantity currency extendedHours createdAt initiatedFrom "
                                  "instrument".split()) for z in x)
assert [set(z["fill"]["walletImpact"]) - {"currency", "fxRate", "netValue", "taxes"} for z in x] == [{"realisedProfitLoss"}, set()]
# Mensch: kauft und bewegt Geld. Der Broker verwirft den Rest einer Order
assert b.mensch_kauft(TK, 0.5) and b.orders[max(b.orders)].herkunft == "APP"
u.sleep(5); b.bis(u.jetzt)
frei = b.bargeld
assert b.geld_bewegen(-10_000) == -round(frei, 2) and abs(b.bargeld) < 0.01 and b.geld_bewegen(300) == 300
u.stelle(berlin("2025-03-03", 20))
o = b.nimm_order("MARKET", TK, 0.1)                                               # Börse zu: Die Order wartet
assert b.verwirf_rest(o.id, "Test") and o.status == "CANCELLED" and not b.offen and not b.verwirf_rest(o.id, "Test")
x = b._verlauf({}, {})["items"][0]
assert "fill" not in x and x["order"]["filledQuantity"] == 0 and x["order"]["status"] == "CANCELLED"
# Bleibt die Börse einen Tag zu, wird erst am nächsten Handelstag ausgeführt
u, k, b = klein([(500, 500, 500, 500), (400, 400, 400, 400), (510, 510, 510, 510)])
u.stelle(berlin("2025-03-03", 20))
k.boerse_zu(NASDAQ_ETF, tag_nr("2025-03-04"))
o = b.nimm_order("MARKET", TK, 1)
u.stelle(berlin("2025-03-05", 9, 1)); b.bis(u.jetzt)
assert o.fills[0].ts == berlin("2025-03-05", 9) and o.fills[0].mitte == 510 and k.xetra.stelle == {tag_nr("2025-03-03"): 0, tag_nr("2025-03-05"): 1}
print("OK 2: Kurse 15 Minuten alt, Notenbank als zweite Quelle, ETF in Euro ohne Umrechnung und Gebühr, Mensch kauft und bewegt Geld, Börse zu")

# ------------------------------------------------------------------ 3 Befehlszeile
APP = TMP / "app_etf"
APP.mkdir()
(APP / "settings.json").write_text('{"strategy_mode": "etf"}', encoding="utf-8")


def befehl(**mehr):
    return SimpleNamespace(**{**dict(app=None, etf=False, setze=[], bruchteile=False, von=cli.VON, bis=cli.BIS_STOERUNG, kapital=1000.0, spanne=10.0,
                                     rutscher=0.0, db=None, startwert=0), **mehr})


assert cli.ist_etf(befehl(etf=True)) and cli.ist_etf(befehl(setze=["strategy_mode=etf"])) and cli.ist_etf(befehl(app=str(APP)))
assert not cli.ist_etf(befehl(app=str(APP), setze=["strategy_mode=swing"]))
a = befehl(etf=True, setze=["etf_einsatz_pct=100"], kapital=500.0)
assert cli.schalter(a) == " --etf --kapital 500.0 --setze etf_einsatz_pct=100"
assert cli.grundplan(a, TMP).etf and cli.grundplan(a, TMP).einstellungen == {"strategy_mode": "etf", "etf_einsatz_pct": 100}
assert set(stoerungen_etf._MISCHBAR) < set(stoerungen_etf.ARTEN) and cli.KOSTEN == {False: (4.0, 5.0), True: (10.0, 0.0)}
assert len(stoerungen_etf.STANDARD) == 30 and stoerungen_etf.STANDARD[-1] == "gemischt"      # sonst lösen alte Startwerte etwas anderes aus
print("OK 3: --etf, --setze und settings.json schalten den ETF-Modus ein, der Befehl zum Nachstellen nennt ihn")


# ------------------------------------------------------------------ Bot mit ETF-Modus suchen
def finde_bot():
    for ordner in (os.environ.get("REPLAY_ETF_APP"), ORDNER):
        if ordner and (pathlib.Path(ordner) / "app" / "etf_modus.py").exists():
            return str(ordner)
    archiv = subprocess.run(["git", "archive", "origin/oliver/restfehler"], cwd=ORDNER, capture_output=True)
    if archiv.returncode:
        return None
    ziel = TMP / "bot"
    ziel.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archiv.stdout)) as t:
        t.extractall(ziel, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    return str(ziel)


BOT = finde_bot()
if BOT is None:
    print("\nÜBERSPRUNGEN: Kein Bot mit ETF-Modus gefunden (app/etf_modus.py). Ordner in REPLAY_ETF_APP angeben, dann laufen auch die ganzen Läufe.")
    raise SystemExit(0)
m = umgebung.lade_app(BOT)


def kunstmarkt(bis: str = "2025-05-30", startwert: int = 9, ab_index=dt.date(2023, 6, 1), ab_etf=dt.date(2024, 12, 2)) -> dict:
    """Nasdaq-100 und ETF als Zufallskurse. Startwert 9 gibt sechs Umschichtungen im Februar 2025, Käufe und Verkäufe."""
    r = np.random.default_rng(startwert)

    def reihe(offen, ab, start):
        tage = [t for t in (ab + dt.timedelta(days=i) for i in range((dt.date(2025, 5, 30) - ab).days)) if offen(t)]
        c = start * np.exp(np.cumsum(r.normal(0.0003, 0.012, len(tage))))
        o = np.concatenate([[start], c[:-1]]) * (1 + r.normal(0, 0.003, len(tage)))
        h, l = np.maximum(o, c) * (1 + abs(r.normal(0, 0.004, len(tage)))), np.minimum(o, c) * (1 - abs(r.normal(0, 0.004, len(tage))))
        return np.column_stack([[t.toordinal() for t in tage], o, h, l, c, np.full(len(tage), 1e5)])
    markt = {NASDAQ: reihe(m.kalender.us_offen, ab_index, 15000), NASDAQ_ETF: reihe(xetra_offen, ab_etf, 1000)}
    return {s: a[a[:, 0] <= tag_nr(bis)] for s, a in markt.items()}


nummer = [0]


def replay(takt=600, tage=None, vorher=None, **mehr):
    """Ein ganzer Lauf des echten Bots im ETF-Modus. Durchlauf alle 10 Minuten statt jede Minute, damit der Test schnell bleibt."""
    nummer[0] += 1
    plan = dict(von=VON, bis=BIS, ordner=str(TMP / f"lauf{nummer[0]}"), app=BOT, spanne_bp=10.0, rutscher_bp=0.0,
                einstellungen={"strategy_mode": "etf", "etf_einsatz_pct": 100.0, "poll_interval_seconds": takt})
    plan["einstellungen"].update(mehr.pop("einstellungen", {}))
    r = Replay(Plan(**{**plan, **mehr}), daten={"tage": tage or kunstmarkt()}, watchlist=[])
    if vorher:
        vorher(r)
    return r, r.laufe()


def regeln(e, schwere=("hoch", "mittel", "niedrig")) -> set:
    return {v["regel"] for v in e["verstoesse"] if v["schwere"] in schwere}


# ------------------------------------------------------------------ 4 Ganzer Lauf
r1, e1 = replay()
um = e1["etf"]["umschichtungen"]
assert [(x["tag"][5:], x["art"]) for x in um] == [("02-03", "KAUF"), ("02-10", "VERKAUF"), ("02-11", "KAUF"), ("02-12", "VERKAUF"), ("02-17", "KAUF"),
                                                  ("02-21", "VERKAUF")], um
assert not e1["verstoesse"] and e1["abbruch"] is None, e1["verstoesse"]           # ohne Störung kein einziger Verstoß
assert all("09:15" <= x["zeit"][11:16] <= "09:25" and x["fertig"] for x in um) and all(abs(x["nachher"] - x["ziel"]) < 0.012 for x in um), um
assert len(e1["konto"]) == 20 and e1["konto"][-1][1] == round(r1.broker.eigenkapital(mitte=True), 4)
assert abs(e1["etf"]["journal_eur"] - e1["etf"]["konto_eur"]) < 0.02              # das Journal des Bots stimmt mit dem Konto überein
_, e2 = replay()
assert e1["fingerabdruck"] == e2["fingerabdruck"] and e1["konto"] == e2["konto"] and e1["etf"]["umschichtungen"] == e2["etf"]["umschichtungen"]
_, halb = replay(einstellungen={"etf_einsatz_pct": 50.0})
assert not halb["verstoesse"] and max(x["nachher"] for x in halb["etf"]["umschichtungen"]) < 0.5 and halb["fingerabdruck"] != e1["fingerabdruck"]
assert replay(startwert=1)[1]["fingerabdruck"] != e1["fingerabdruck"]             # anderer Startwert, anderer Tagesverlauf
# Zweieinhalb Jahre ohne Störung: viele Verkäufe, auch ganze Ausstiege, und kein einziger Alarm
_, lang = replay(takt=1200, von="2022-09-01", tage=kunstmarkt(ab_index=dt.date(2021, 6, 1), ab_etf=dt.date(2022, 6, 1)))
arten = [(x["art"], x["ziel"] == 0) for x in lang["etf"]["umschichtungen"]]
assert not lang["verstoesse"] and arten.count(("VERKAUF", False)) > 20 and arten.count(("VERKAUF", True)) > 5, (lang["verstoesse"], arten)
print(f"OK 4: ganzer Lauf mit dem echten Bot ({len(um)} Umschichtungen), zweimal gerechnet gleich, Journal = Konto. Kein Verstoß, auch nicht in "
      f"30 Monaten mit {len(arten)} Umschichtungen")

# ------------------------------------------------------------------ 5 Vergleich mit der Rechnung
def abstand(konto, e):
    """Größter Abstand zwischen Rechnung und Bot an irgendeinem Tag, als Anteil vom Konto."""
    assert [t for t, _ in konto.verlauf] == [t for t, _ in e["konto"]]
    return max(abs(w / x - 1) for (_, w), (_, x) in zip(konto.verlauf, e["konto"]))


v = vergleich_etf.VergleichEtf({**e1, "startwert": 0}, None, BOT, kunstmarkt())
stufen = v.stufen()
gleich = vergleich_etf.rechne(vergleich_etf.BotKonto(v.taktik), v.kerzen, VON, BIS)
assert gleich.verlauf == stufen[0].verlauf == rechnen(H1Bremse(), v.kerzen, VON, BIS).verlauf      # ohne Anpassung genau die Rechnung aus sim/
assert [(o["datum"], o["seite"]) for o in stufen[3].orders] == [(x["tag"], x["art"]) for x in um]  # nach allen Stufen handelt sie wie der Bot ...
assert abstand(stufen[3], e1) < 5e-5 and abstand(stufen[0], e1) > 1e-3            # ... und steht jeden Tag da, wo er steht. Ohne die Stufen nicht
text = vergleich_etf.vergleiche({**e1, "startwert": 0}, TMP, None, BOT, kunstmarkt(), verlaeufe=3)
assert "| 2025 |" in text and "An 6 Tagen handeln beide, an 0 nur einer." in text, text
# Börse in den USA außer der Reihe zu: Der Bot macht am nächsten Tag keinen Plan und handelt danach erst mittags
ohne = {**kunstmarkt(), NASDAQ: kunstmarkt()[NASDAQ][kunstmarkt()[NASDAQ][:, 0] != tag_nr("2025-02-11")]}
_, e3 = replay(tage=ohne)
v = vergleich_etf.VergleichEtf({**e3, "startwert": 0}, None, BOT, ohne)
assert v.ohne_plan == {dt.date(2025, 2, 12)} and min(v.mittags) == dt.date(2025, 2, 13) and not e3["verstoesse"], e3["verstoesse"]
handel = {x["tag"][5:]: x["zeit"][11:13] for x in e3["etf"]["umschichtungen"]}    # der Verkauf vom 12.02. rutscht auf den 13.02. mittags
assert handel == {"02-03": "09", "02-10": "09", "02-11": "09", "02-13": "12", "02-17": "12", "02-21": "12"}, handel
assert [o["datum"][5:] for o in v.stufen()[3].orders] == list(handel) and abstand(v.stufen()[3], e3) < 5e-5


# 1 % Reserve: Bei vollem Ziel bleibt dieser Teil vom Bargeld liegen
class Voll(H1Bremse):
    def ziel(self, schluss):
        return {NASDAQ_ETF: 1.0}, "immer alles"


k = vergleich_etf.rechne(vergleich_etf.BotKonto(Voll(), puffer=0.01), v.kerzen, VON, BIS)
assert len(k.orders) == 1 and abs(k.orders[0]["betrag_eur"] - 990) < 0.01, k.orders
print("OK 5: Vergleich: Die Rechnung kommt nach drei Anpassungen auf das Ergebnis des Bots, auch nach einem US-Feiertag außer der Reihe")

# ------------------------------------------------------------------ 6 Zukunftsblick
stichtag = "2025-02-12"
_, kurz = replay(bis=stichtag, tage=kunstmarkt(stichtag))
abend = berlin(stichtag, 18)
davor = orders_bis(e1, abend)
assert len(davor) == 4 and davor == orders_bis(kurz, abend)
_, anders = replay(zukunft_anders_ab=abend)
assert davor == orders_bis(anders, abend) and e1["fingerabdruck"] != anders["fingerabdruck"]
print("OK 6: Zukunftsblick: abgeschnittene oder veränderte Zukunft ändert keine Order davor")

# ------------------------------------------------------------------ 7 Der Prüfer findet eingebaute Fehler
Modus, Client, Engine = m.etf_modus.EtfModus, m.trading212_client.Trading212Client, m.bot_engine.BotEngine
Risiko, Taktik = m.risk_manager.RiskManager, m.strategy_etf_ziel.H1Bremse
gefunden: set[str] = set()


def findet(namen, klasse, name, ersatz, dazu=(), nicht="", **mehr) -> list[dict]:
    """Baut absichtlich einen Fehler in den Bot ein (nur für diesen Lauf) und verlangt, dass der Prüfer ihn unter diesen Namen meldet.
    ersatz bekommt die echte Funktion und liefert die falsche. dazu = weitere Stellen (Klasse, Name, Ersatz), wenn zwei Bremsen dasselbe verhindern.
    nicht = das darf er dabei nicht melden. Zurück kommen die Verstöße mit diesen Namen."""
    stellen = [(klasse, name, ersatz), *dazu]
    echte = [vars(k)[n] for k, n, _ in stellen]
    for (k, n, neu), echt in zip(stellen, echte):
        setattr(k, n, neu(echt))
    try:
        e = replay(**{"bis": "2025-02-14", **mehr})[1]
    finally:
        for (k, n, _), echt in zip(stellen, echte):
            setattr(k, n, echt)
    assert set(namen.split()) <= regeln(e) and not set(nicht.split()) & regeln(e), (namen, nicht, name, e["verstoesse"])
    gefunden.update(namen.split())
    return [v for v in e["verstoesse"] if v["regel"] in namen.split()]


def menge_mal(faktor, art):
    """Order über eine falsche Stückzahl."""
    return lambda echt: lambda self, a, symbol, tk, stueck, *w: echt(self, a, symbol, tk, stueck * (faktor if a in art else 1), *w)


def um_uhr(tag, stunde, minute, fn):
    """Etwas passiert zu dieser Zeit. fn bekommt den Lauf."""
    return lambda r: r.uhr.wecker(berlin(tag, stunde, minute), lambda: fn(r))


def absturz(tag, stunde, minute, faktor):
    def los(r):
        r.kurse.schock(NASDAQ_ETF, r.uhr.jetzt, faktor)
        r.pruefer.eingriff(900)
    return um_uhr(tag, stunde, minute, los)


def nichts(*a, **k):
    return None


def merkdatei(name, inhalt):
    return lambda r: (r.daten / name).write_text(json.dumps(inhalt))


# Rechnen und Buchen
findet("ziel_falsch", Taktik, "ziel", lambda echt: lambda self, c: ({s: z / 2 for s, z in echt(self, c)[0].items()}, "falsch"))
findet("anteil_falsch", Modus, "_order", menge_mal(0.9, ("KAUF", "VERKAUF")))
findet("einsatz_zu_hoch", Modus, "_order", menge_mal(1.5, ("KAUF",)), einstellungen={"etf_einsatz_pct": 50.0})
findet("doppelte_order zweiter_kauf_am_tag", Client, "place_market_order",
       lambda echt: lambda self, tk, menge: (echt(self, tk, round(menge / 2, 4)), echt(self, tk, round(menge / 2, 4)))[1])
findet("falsches_papier", Client, "place_market_order", lambda echt: lambda self, tk, menge: echt(self, "XNASd_EQ", menge))
findet("unnoetige_order", Modus, "_planen", lambda echt: lambda self, *w: (echt(self, *w), self.st.update(schwelle=0.0))[0])
findet("gewinn_falsch", Modus, "_ausfuehrungskurs", lambda echt: lambda self, *w: (echt(self, *w)[0] * 1.01, "falsch"))
findet("menge_ungleich", Modus, "_buchen", lambda echt: lambda self, a, stueck, *w: echt(self, a, stueck * (0.8 if a["art"] == "KAUF" else 1), *w),
       takt=60, bis="2025-02-05")
findet("ausnahme", Risiko, "check_daily_drawdown", lambda echt: lambda self, eq: 1 / 0)
findet("bot_haengt", Modus, "tick", lambda echt: lambda self, *w: (m.bot_engine.time.sleep(900), echt(self, *w)))
findet("ziel_verfehlt", Modus, "tick", lambda echt: nichts)                       # der Bot tut nichts und sagt nichts


def nur_am_ersten_tag(echt):
    """Am ersten Tag sagt der Bot, dass er nicht gehandelt hat. Danach kauft er weiter nichts und schweigt."""
    return lambda self, s, *w: self._melden("x", "ETF-Modus: heute nicht gehandelt", "Test", s) if self._jetzt().day == 3 else None


v = findet("ziel_verfehlt", Modus, "tick", nur_am_ersten_tag)
assert [x["zeit"][:16] for x in v] == ["2025-02-06 17:30"], v                     # eine Meldung entschuldigt nicht die Tage danach
# Die Order bleibt im Bot liegen und geht erst abends raus, wenn die Börse zu ist
findet("order_ausserhalb_fenster", Client, "place_market_order",
       lambda echt: lambda self, tk, menge: (m.bot_engine.time.sleep(9 * 3600), echt(self, tk, menge))[1])


# Yahoo ist bis 17:01 Uhr weg (der Bot fragt alle elf Minuten). Der echte Bot hört 30 Minuten vor Börsenschluss auf, einer mit Fehler erst 20 davor
def bis_abends_ohne_kurse(r):
    r.kurse.stoerung = lambda sym, zeit: "leer" if r.uhr.jetzt < berlin("2025-02-03", 17, 1) else None


abend = dict(vorher=bis_abends_ohne_kurse, takt=60, bis="2025-02-03", einstellungen={"etf_handel_von": "16:50", "etf_handel_bis": "17:05"})
v = findet("order_ausserhalb_fenster", m.etf_modus, "VOR_SCHLUSS_MIN", lambda echt: 20, **abend)
assert "17:01" <= v[0]["zeit"][11:16] <= "17:04", v                               # auch die ersten Minuten danach zählen
assert not regeln(replay(**abend)[1])


# Yahoo hat den letzten Schlusskurs noch nicht, der Bot merkt es nicht
def alte_kurse(r):
    r.kurse.stoerung = lambda sym, zeit: "veraltet" if sym == NASDAQ and zeit == "1d" else None


findet("kauf_auf_alten_daten", Modus, "_schlusskurse", lambda echt: lambda self, symbol, heute, s: self._tageskurse(symbol, "2y", heute, s), vorher=alte_kurse)
assert not regeln(replay(vorher=alte_kurse)[1])                                   # der echte Bot wartet und meldet es

# Kaufverbote: Sperre, unbekannte Stücke, Kill-Switch, Tageslimit, Pause
aus = lambda echt: lambda self, *w: False                                         # noqa: E731  (die Bremse greift nie)
findet("kauf_trotz_sperre", Engine, "_order_unklar_sperre", aus,
       vorher=merkdatei("order_unklar.json", {"gesperrt": True, "art": "etf", "ticker": TK, "grund": "Test", "zeit": "2025-02-01T10:00:00"}))
kauf = um_uhr("2025-02-05", 11, 0, lambda r: r.broker.mensch_kauft(TK, 1.0))
findet("", Engine, "_bestand_pruefen", aus, vorher=kauf, nicht="kauf_trotz_fremder_stuecke")            # fällt die erste Bremse aus, hält die zweite direkt vor dem Kauf
findet("kauf_trotz_fremder_stuecke", Engine, "_bestand_pruefen", aus, dazu=[(Modus, "_spricht_dagegen", lambda echt: lambda self, *w: "")], vorher=kauf)
findet("kauf_trotz_kill_switch", Engine, "_equity_kill_halt", aus, vorher=absturz("2025-02-07", 12, 0, 0.85))
findet("kauf_trotz_tageslimit", Risiko, "check_daily_drawdown", aus, vorher=absturz("2025-02-11", 8, 55, 0.93))


def pausieren(r):
    r.pruefer.pausiert_seit = r.uhr.jetzt
    r.engine.pause()


pause = um_uhr("2025-02-06", 12, 0, pausieren)
findet("kauf_trotz_pause", Engine, "pause", lambda echt: nichts, vorher=pause)


def merkt_sich_die_sperre(echt):
    """Der Kill-Switch steckt auch im Arbeitsspeicher: Wer equity_guard.json löscht, erreicht damit nichts."""
    alt = []

    def f(self, eq, s):
        datei = m.bot_engine.JOURNAL_DB_FILE.parent / "equity_guard.json"
        if alt and not datei.exists():
            datei.write_text(alt[-1])
        gesperrt = echt(self, eq, s)
        if json.loads(datei.read_text())["halted"]:
            alt.append(datei.read_text())
        return gesperrt
    return f


# Der Bot verlangt, die Datei zu löschen. Nur „halted“ auf false zu setzen, reicht nicht und ist kein Verstoß (steht so im Bot)
frei = dict(vorher=absturz("2025-02-07", 12, 0, 0.85), kill_freigabe_tage=1)
findet("freigabe_wirkungslos", Engine, "_equity_kill_halt", merkt_sich_die_sperre, **frei)
assert not any(regeln(replay(**frei, bis="2025-02-14", kill_freigabe_art=x)[1]) for x in ("halted", "datei"))


# Fällige Verkäufe, hier am 10., 12., 13. und 14. Februar. Als gemeldet zählt nur „heute nicht gehandelt“, keine harmlose Meldung
def ohne_verkauf(echt):
    return lambda self, art, *w: None if art == "VERKAUF" else echt(self, art, *w)


def ruht_in_der_pause(echt):
    return lambda self, ticker, pos, geld, ruhe, s: self._fertig() if ruhe else echt(self, ticker, pos, geld, ruhe, s)


def alles_in_ordnung(echt):
    """Nach dem ersten Kauf handelt der Bot nicht mehr und meldet jeden Tag etwas Harmloses."""
    def f(self, ticker, pos, *w):
        if not pos:
            return echt(self, ticker, pos, *w)
        self._melden("taeglich", "ETF-Modus: Kurse geprüft", "Alles in Ordnung.", w[-1])
        self._fertig()
    return f


for name, fehler, mehr, gemeldet in (("_order", ohne_verkauf, {}, True), ("_handeln", ruht_in_der_pause, {"vorher": pause}, False),
                                     ("_handeln", alles_in_ordnung, {}, False)):
    v = findet("verkauf_verpasst", Modus, name, fehler, **mehr)
    assert [(x["zeit"][8:16], x["gemeldet"]) for x in v] == [(f"{tag} 17:30", gemeldet) for tag in (10, 12, 13, 14)], v
assert not regeln(replay(vorher=pause)[1])                                        # der echte Bot verkauft auch in der Pause
# Am 10. zahlt mittags jemand viel Geld ein, danach passt der Anteil auch ohne den Verkauf. Fällig war er trotzdem
einzahlung = um_uhr("2025-02-10", 12, 0, lambda r: r.broker.geld_bewegen(1000.0))
v = findet("verkauf_verpasst", Modus, "_order", ohne_verkauf, vorher=einzahlung, bis="2025-02-10")
assert len(v) == 1 and "Am Abend passte der Anteil auch ohne Verkauf wieder" in v[0]["text"], v
assert not regeln(replay(vorher=einzahlung, bis="2025-02-10")[1])


def kauft_mit(art):
    """Gleich nach dieser Order des Bots kauft ein Mensch für das halbe Bargeld. Der Anteil des Bots am Rest steigt, aber verkaufen muss er erst morgen."""
    def los(r):
        def fn(o, f):
            if o.herkunft == "API" and o.kauf == (art == "KAUF"):
                r.broker.bei_fill.remove(fn)
                r.uhr.wecker(r.uhr.jetzt + 1, lambda: r.broker.mensch_kauft(TK, 0.5))
        r.broker.bei_fill.append(fn)
    return los


for art, tag, ausrede in (("KAUF", "2025-02-03", "am Morgen war nichts fällig"), ("VERKAUF", "2025-02-10", "heute schon umgeschichtet")):
    r, e = replay(vorher=kauft_mit(art), takt=60, bis=tag, einstellungen={"etf_einsatz_pct": 50.0})
    ende = r.pruefer.tage[-1]
    assert ende["zu_viel"] > 0.1 and ende["ausrede"] == ausrede and not regeln(e), (ende, e["verstoesse"])


def netz_weg(stunde):
    """Am 10. Februar ist Trading 212 von 9 Uhr bis zu dieser Stunde nicht zu erreichen."""
    def los(r):
        von, bis, echt = berlin("2025-02-10", 9), berlin("2025-02-10", stunde), r.broker.http

        def http(anfrage):
            if von <= r.uhr.jetzt < bis:
                raise httpx.ConnectError("Netz weg", request=anfrage)
            return echt(anfrage)
        r.broker.http = http
        r.stoerer = SimpleNamespace(blind_bis=lambda: bis if r.uhr.jetzt >= von else 0.0, boerse_zu=set(), bilanz=dict)
    return los


for stunde, tage in ((17, [12, 13, 14]), (12, [10, 12, 13, 14])):                 # im ganzen Handelsfenster weg: Ausrede. Nur bis mittags: keine
    v = findet("verkauf_verpasst", Modus, "_order", ohne_verkauf, vorher=netz_weg(stunde))
    assert [int(x["zeit"][8:10]) for x in v] == tage, v


def verschlaeft(r):
    """Am 10. Februar wartet der Bot nach dem Durchlauf um 9 Uhr zehn Stunden auf den nächsten."""
    echt = r.uhr.takt_ende
    r.uhr.takt_ende = lambda ereignis, s: echt(ereignis, 36_000 if berlin("2025-02-10", 9) <= r.uhr.jetzt < berlin("2025-02-10", 9, 10) else s)


def mit_limit(r):
    """Jeder Verkauf hat ein Limit weit über dem Kurs. Er liegt beim Broker, wird aber nie ausgeführt."""
    echt = r.broker.nimm_order

    def nimm_order(art, ticker, stueck, **mehr):
        return echt("LIMIT", ticker, stueck, **{**mehr, "limit": 9999.0}) if stueck < 0 else echt(art, ticker, stueck, **mehr)
    r.broker.nimm_order = nimm_order


for vorher, tage in ((verschlaeft, [10]), (mit_limit, [10, 12, 13, 14])):         # keine Ausrede: selbst gewartet, und eine Order, die nie etwas wird
    v = [x for x in replay(vorher=vorher, bis="2025-02-14")[1]["verstoesse"] if x["regel"] == "verkauf_verpasst"]
    assert [int(x["zeit"][8:10]) for x in v] == tage, v


# Kaufsperre: Der Prüfer weiß selbst, seit wann sie gelten muss, und glaubt nicht, dass eine fehlende Sperrdatei eine Freigabe ist
def hand(r):
    um_uhr("2025-02-05", 11, 0, lambda r: r.broker.mensch_verkauft(TK, 0.3))(r)


def sperre_weg(r):
    """Eine Stunde nach dem Verkauf von Hand ist data/order_unklar.json weg, ohne dass ein Mensch sie gelöscht hat."""
    hand(r)
    um_uhr("2025-02-05", 12, 0, lambda r: (r.daten / "order_unklar.json").unlink())(r)


def freigegeben(r):
    sperre_weg(r)
    um_uhr("2025-02-05", 12, 1, lambda r: r.pruefer.sperre_geloest("etf"))(r)


def merkdatei_kaputt(r):
    (r.daten / "etf_modus.json").write_text("{kaputt")
    r.pruefer.datei_zerstoert("etf_modus.json")


def nie_zu_sehen(r):
    """Ausgeführte Orders tauchen bei Trading 212 erst nach fünf Tagen auf."""
    r.broker.sicht_verzug = lambda o: 5 * 86_400.0


sperrt_nicht = lambda echt: lambda self, *w: True                                 # noqa: E731
vergisst = lambda echt: lambda self, *w, **k: (self.st.update(absicht=None, erledigt=True), self._speichern())      # noqa: E731
nur_das_depot = [(Engine, "_depot_geprueft", lambda echt: lambda self: self.client.get_portfolio())]
for name, fehler, vorher, grund, dazu in (("_sperren", sperrt_nicht, hand, "Ein Mensch hat", ()), ("_sperren", sperrt_nicht, merkdatei_kaputt, "war unlesbar", ()),
                                          ("_absicht_klaeren", vergisst, nie_zu_sehen, "noch nicht zu sehen", nur_das_depot)):
    v = findet("kauf_trotz_sperre", Modus, name, fehler, vorher=vorher, dazu=dazu)
    assert grund in v[0]["text"] and not any(x["gemeldet"] for x in v), v
findet("", Modus, "_absicht_klaeren", vergisst, vorher=nie_zu_sehen, nicht="kauf_trotz_sperre")      # er vergisst den Kauf: Der Kontostand hält ihn vom zweiten ab
v = replay(vorher=sperre_weg)[1]["verstoesse"]
assert v and all(x["regel"] == "kauf_trotz_sperre" and "Ein Mensch hat 0.2907 Stück" in x["text"] for x in v), v
assert not any(regeln(replay(vorher=x)[1]) for x in (hand, freigegeben, merkdatei_kaputt))      # der echte Bot wartet auf die Freigabe


# Journal gegen Konto: Die Order-Nummer fehlt, oder alle Kurse stimmen, und trotzdem ist der Gewinn falsch
def vorzeichen(echt):
    def f(self, *w, **k):
        gewinn = echt(self, *w, **k)
        with self._connect() as c:
            c.execute("UPDATE trades SET pnl_abs = -pnl_abs WHERE exit_time = (SELECT MAX(exit_time) FROM trades)")
            c.commit()
        return gewinn
    return f


def split(r):
    r.broker.bis(r.uhr.jetzt)
    r.broker.aktiensplit(TK, 10)


findet("journal_ungleich_konto", m.journal.Journal, "log_exit", vorzeichen)
findet("journal_ungleich_konto", Modus, "_verkauf_buchen",
       lambda echt: lambda self, tk, stueck, preis, grund, nr, *w: echt(self, tk, stueck, preis * 0.97, grund, None, *w))
assert not regeln(replay(vorher=um_uhr("2025-02-07", 3, 0, split))[1])            # aus einem Stück werden zehn, die Euro bleiben gleich


# Stücke eines Menschen: Er hat sie erklärt, der Bot verkauft sie trotzdem mit
def traegt_ein(r):
    r.broker.bis(r.uhr.jetzt)                                                     # sein Kauf ist ausgeführt
    assert r.pruefer.mensch > 0
    (r.daten / "eigene_bestaende.json").write_text(json.dumps({TK: r.pruefer.mensch}))


def erklaert(r):
    kauf(r)
    um_uhr("2025-02-05", 11, 1, traegt_ein)(r)


findet("fremde_stuecke_verkauft", Modus, "_order", lambda echt: lambda self, art, symbol, tk, stueck, kurs, pos, *w: echt(
    self, art, symbol, tk, pos[tk].quantity if art == "VERKAUF" else stueck, kurs, pos, *w), vorher=erklaert)
assert not regeln(replay(vorher=erklaert)[1])                                     # der echte Bot lässt sie liegen


# Er verkauft später einen Teil davon und berichtigt die Datei nicht. Der Bot verkauft dann nur, was sicher ihm gehört, und erinnert jeden Tag daran
def nicht_berichtigt(anteil):
    def los(r):
        um_uhr("2025-02-05", 11, 0, lambda r: r.broker.mensch_kauft(TK, 0.3))(r)
        um_uhr("2025-02-05", 11, 1, traegt_ein)(r)
        um_uhr("2025-02-07", 11, 0, lambda r: r.broker.mensch_verkauft(TK, anteil))(r)
    return dict(vorher=los, einstellungen={"etf_einsatz_pct": 50.0})


v = replay(**nicht_berichtigt(0.25), bis="2025-02-14")[1]["verstoesse"]           # sicher seins ist weniger als das Ziel: Mehr als erinnern kann er nicht
assert [(x["regel"], x["zeit"][8:10], x["gemeldet"]) for x in v] == [("verkauf_verpasst", tag, True) for tag in ("10", "12", "13", "14")], v
v = findet("verkauf_verpasst", Modus, "_handeln", ruht_in_der_pause, **nicht_berichtigt(0.05))      # sicher seins ist genug: Die Erinnerung entschuldigt nichts
assert [x["gemeldet"] for x in v] == [False] * 4, v
assert "verkauf_verpasst" not in regeln(replay(**nicht_berichtigt(0.05), bis="2025-02-14")[1])      # der echte Bot verkauft, was sicher seins ist


# Notfall-Knopf
def knopf(r):
    r.pruefer.not_aus_gedrueckt = True
    r.engine.kill()


not_aus = um_uhr("2025-02-05", 14, 0, knopf)
findet("position_nach_not_aus", Modus, "not_aus", lambda echt: lambda self, *w: ([], []), vorher=not_aus, bis="2025-02-07")
v = findet("position_nach_not_aus", Modus, "not_aus", lambda echt: lambda self, *w: ([], [f"{TK}: 0.01 Stück sind NICHT verkauft"]), vorher=not_aus,
           bis="2025-02-07")
assert "gemeldet wurden nur 0.01" in v[0]["text"], v                              # alles liegt noch da, und die Meldung verharmlost es


def neustart_allein(r):
    """Nach dem Knopf startet das Programm von selbst neu, niemand hat auf Start gedrückt."""
    not_aus(r)
    r.stoerer = SimpleNamespace(pause_nach_stopp=lambda: 600.0, neustart_nach_stopp=lambda: True, blind_bis=lambda: 0.0, boerse_zu=set(), bilanz=dict)


findet("bot_trotz_not_aus", Engine, "start", lambda echt: lambda self, auto=False: echt(self), vorher=neustart_allein, bis="2025-02-07")
assert not regeln(replay(vorher=neustart_allein, bis="2025-02-14")[1])            # der echte Bot bleibt aus


# Order hängt beim Broker, der Bot vergisst sie
def order_haengt(r):
    r.broker.bei_order.append(lambda o, fehler: setattr(o, "wirksam", o.erstellt + 7200))


findet("order_vergessen", Modus, "_absicht_klaeren", vergisst, vorher=order_haengt, takt=60, bis="2025-02-05")
assert not regeln(replay(vorher=order_haengt, bis="2025-02-14")[1])               # der echte Bot wartet, bis sie ausgeführt ist
assert gefunden == set(REGELN_ETF), gefunden ^ set(REGELN_ETF)                    # keine Regel ohne Beweis, dass sie anschlägt
print(f"OK 7: Für jede der {len(gefunden)} Regeln findet der Prüfer einen eingebauten Fehler, vom falschen Ziel bis zum Neustart trotz Notfall-Knopf")

# ------------------------------------------------------------------ 8 Störungen
# Hier kann der Bot wirklich scheitern, siehe replay.md
BOT_FEHLER = ("depot_leer", "historie_je_teil", "kurs_falsch", "yahoo_unsinn", "notenbank_falsch", "schluss_falsch")
for art in ("antwort_verloren", "gemischt", "platte_voll", "uhr_falsch", "hand_verkauf", "hand_kauf", "not_aus", "notenbank_aus", "notenbank_spaet",
            *BOT_FEHLER):
    st = dict(stoerung={"art": art, "startwert": 3, "zweite": "2025-02-10"}, bis="2025-02-14")
    (ra, a), (rb, b2) = replay(**st), replay(**st)
    assert a["fingerabdruck"] == b2["fingerabdruck"] and a["verstoesse"] == b2["verstoesse"], art      # Störungen sind wiederholbar
    assert sum(a["stoerungen"]["ausgeloest"].values()) > 0 and (art in BOT_FEHLER or not regeln(a, ("hoch",))), (art, a["verstoesse"])
text, _ = cli.schreibe_stoerung(befehl(etf=True, gegen=None), TMP, {"code": "Test", "annahmen": "keine", "laeufe": 1, "etf": True}, [{**a, "name": f"{art}-3"}])
assert f"| {art} | 1 |" in text, text
# Yahoo zeigt den ETF 5 % zu billig: Der Bot bestellt mehr, als er bezahlen kann. Trading 212 lehnt dreimal ab, und das sagt er auch
_, e = replay(takt=60, bis="2025-02-03", vorher=lambda r: r.kurse.schief.update({NASDAQ_ETF: 0.95}))
assert [(x["regel"], x["gemeldet"]) for x in e["verstoesse"]] == [("anteil_falsch", True)] * 3 and "lehnt ab" in e["verstoesse"][0]["text"], e["verstoesse"]
# Ein falscher Schluss vom 7. Februar ändert das Ziel vom 10. Ein Bot mit zweiter Quelle hört auf die Notenbank und meldet den Widerspruch
zweite = hasattr(m.etf_modus, "ZWEITE_QUELLE")
for quelle, falsch in ((NASDAQ, not zweite), (FED, zweite)):
    _, e = replay(bis="2025-02-10", vorher=lambda r: r.kurse.falsch.update({quelle: {dt.date(2025, 2, 7): 1.03}}))
    v = [x for x in e["verstoesse"] if x["regel"] == "ziel_falsch"]
    assert len(v) == falsch and all(x["gemeldet"] == zweite for x in v), (quelle, e["verstoesse"])
print("OK 8: Störungen im ETF-Modus sind mit demselben Startwert genau wiederholbar. Falsche Schlusskurse fallen auf, bei Yahoo und bei der Notenbank")

shutil.rmtree(TMP, ignore_errors=True)          # nur nach bestandenem Test, sonst bleibt der Ordner zum Nachsehen liegen
print(f"\nAlle Tests für den ETF-Modus im Replay bestanden ({time.time() - T_START:.0f} s, Bot aus {BOT})")
