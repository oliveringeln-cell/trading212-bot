"""Tests für den Replay (sim/replay/). Künstliche Kurse, keine Datenbank, kein Netz, kein Broker.
Start:  python tests/test_replay.py   (aus dem Projektordner, rund 20 Sekunden)"""
import datetime as dt
import inspect
import os
import pathlib
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from types import ModuleType, SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

import curl_cffi
import httpx
import numpy as np
import pandas as pd

from sim.replay import __main__ as cli, stoerungen, umgebung
from sim.replay.broker import BASIS_URL, Abgelehnt, Broker, Episode, Fill, Order
from sim.replay.eichung import form
from sim.replay.kurse import NY, Kalender, Kurse, Tagesverlauf, erzeuge_verlauf
from sim.replay.lauf import Plan, Replay
from sim.replay.pruefer import Pruefer
from sim.replay.uhr import Neustart, Uhr, UhrSperre, Zeitersatz, echte_uhr
from sim.replay.zukunft import orders_bis

T_START = time.time()
m = umgebung.lade_app()
TMP = pathlib.Path(tempfile.mkdtemp(prefix="replay_test_")).resolve()      # auf dem Mac ist /var ein Link auf /private/var


def ny(tag: str, stunde: int, minute: int = 0, sekunde: int = 0) -> float:
    d = dt.date.fromisoformat(tag)
    return dt.datetime(d.year, d.month, d.day, stunde, minute, sekunde, tzinfo=NY).timestamp()


def fehlercode(fn) -> str:
    try:
        fn()
    except Abgelehnt as exc:
        return exc.code
    return "angenommen"


# ------------------------------------------------------------------ 1 Uhr
uhr = Uhr(ny("2025-03-07", 10), zone="Europe/Berlin")
echt = (m.bot_engine.datetime, m.bot_engine.time, m.bot_engine.pd, m.journal.datetime)
with Zeitersatz(uhr):
    b = m.bot_engine
    assert b.datetime.now(dt.timezone.utc).isoformat() == "2025-03-07T15:00:00+00:00"
    assert b.datetime.now().isoformat() == "2025-03-07T16:00:00"                 # Ortszeit des Rechners (Berlin)
    assert b.pd.Timestamp.now(tz="America/New_York").hour == 10
    assert isinstance(b.datetime.now(), dt.datetime) and b.pd.Timestamp("2024-01-02").year == 2024
    t0, m0 = b.time.time(), b.time.monotonic()
    b.time.sleep(90)                                                              # wartet nicht, stellt die Uhr
    assert b.time.time() - t0 == 90 and b.time.monotonic() - m0 == 90
    b.time.sleep(8 * 3600 + 59 * 60)                                              # nach New Yorker Mitternacht
    assert b.datetime.now().date().isoformat() == "2025-03-08"
assert (m.bot_engine.datetime, m.bot_engine.time, m.bot_engine.pd, m.journal.datetime) == echt     # alles zurück
# Auch einzeln importierte Zeit-Funktionen (from time import monotonic_ns) lesen die künstliche Uhr
probe = sys.modules["app.probe"] = ModuleType("app.probe")
probe.monotonic_ns, probe.time_ns, probe.perf_counter, probe.ctime, probe.Timer = \
    time.monotonic_ns, time.time_ns, time.perf_counter, time.ctime, threading.Timer
with Zeitersatz(uhr):
    assert probe.time_ns() == int(uhr.jetzt * 1e9) and probe.monotonic_ns() == int(uhr.monotonic() * 1e9)
    assert probe.perf_counter() == uhr.monotonic() and probe.ctime().startswith("Sat Mar  8")
    try:
        probe.Timer(1, print)
        raise AssertionError("threading.Timer würde im Replay in echter Zeit laufen")
    except NotImplementedError:
        pass
del sys.modules["app.probe"]
# Der Bot-Code liest nirgends an der künstlichen Uhr vorbei, und die Suche danach findet eingebaute Stellen
assert echte_uhr(m.ordner) == [], echte_uhr(m.ordner)
falle = TMP / "falle" / "app"
falle.mkdir(parents=True)
(falle / "a.py").write_text("import time\nimport numpy as np\nfrom threading import Timer\nfrom time import time_ns\n\ndef f():\n    import time\n"
                            "    from datetime import timedelta, datetime\n    return time.clock_gettime(0), np.datetime64('now')\n", encoding="utf-8")
funde = [x.split(" ", 1)[1] for x in echte_uhr(TMP / "falle")]
assert sorted(funde) == sorted(["from threading import Timer", "import time innerhalb einer Funktion", "from datetime import datetime",
                                "time.clock_gettime", 'datetime64("now")']), funde
folge = []
uhr.wecker(uhr.jetzt + 20, lambda: folge.append(("b", uhr.jetzt)))
uhr.wecker(uhr.jetzt + 10, lambda: folge.append(("a", uhr.jetzt)))
start = uhr.jetzt
uhr.sleep(60)
assert folge == [("a", start + 10), ("b", start + 20)] and uhr.jetzt == start + 60
try:
    try:
        raise Neustart(5, "Test")
    except Exception:                                                             # so fängt der Bot Fehler ab
        raise AssertionError("Ein Neustart darf nicht wie ein normaler Fehler abgefangen werden")
except Neustart:
    pass
# Sperre des gehärteten Bots: Ein Knopfdruck mitten im Kauf läuft erst, wenn der Bot sie ganz losgelassen hat
sperre, folge = UhrSperre(), []
with sperre:
    with sperre:
        sperre.danach(lambda: folge.append("Knopf"))
    folge.append("Kauf fertig")
assert folge == ["Kauf fertig", "Knopf"] and not sperre.besetzt()
try:
    with sperre:
        sperre.danach(lambda: folge.append("Knopf nach Absturz"))
        raise Neustart()
except Neustart:
    assert len(folge) == 2 and not sperre.besetzt()
print("OK 1: künstliche Uhr ersetzt alle Zeit-Aufrufe in app/, Wecker in richtiger Reihenfolge, danach alles wie vorher")

# ------------------------------------------------------------------ 2 Tagesverläufe
rng = np.random.default_rng(1)
for i in range(400):
    o, c = 100 * np.exp(rng.normal(0, 0.02, 2))
    h, l = max(o, c) * (1 + abs(rng.normal(0, 0.01))), min(o, c) * (1 - abs(rng.normal(0, 0.01)))
    if i % 5 == 0:
        l = o                                                                     # Eröffnung = Tief
    if i % 7 == 0:
        h = max(o, c)                                                             # Schluss oder Eröffnung = Hoch
    l = min(l, o, c)
    n = (78, 42, 12, 6, 2)[i % 5]
    p = erzeuge_verlauf(o, h, l, c, n, np.random.default_rng(i))
    assert p.shape == (n, 4) and p[0, 0] == o and p[-1, 3] == c and p.max() == h and p.min() == l, (i, o, h, l, c)
    assert (p == erzeuge_verlauf(o, h, l, c, n, np.random.default_rng(i))).all()   # gleicher Startwert, gleicher Verlauf
    q = erzeuge_verlauf(o, h, l, c, 78, np.random.default_rng(i), zuerst="tief").ravel()
    assert o == h or q.argmin() < q.argmax(), i                                   # vorsichtiger Modus: erst das Tief
assert (erzeuge_verlauf(5, 5, 5, 5, 78, rng) == 5).all()
x = np.linspace(100, 110, 79)                                                     # Tag, der gleichmäßig steigt
f = form(np.stack([x[:-1], x[1:], x[:-1], x[1:]], axis=1))
assert np.allclose(f[:4], [1, 1 / 78, 1, 0]) and f[8] == 1                         # Weg = Spanne, Hoch am Ende, Tief am Anfang
K = Kalender([dt.date(2024, 11, 27).toordinal(), dt.date(2024, 11, 29).toordinal(), dt.date(2024, 12, 2).toordinal()])
assert K.sitzung(ny("2024-11-28", 11)) is None                                     # Thanksgiving
assert K.sitzung(ny("2024-11-29", 12, 59)) and K.sitzung(ny("2024-11-29", 13, 1)) is None      # halber Tag
assert K.letzter_fertiger(ny("2024-11-29", 13, 1)) == dt.date(2024, 11, 29).toordinal()
# Echte 5m-Kerzen zählen nur, wenn sie zur Tageskerze passen, sonst fehlt ein Aktiensplit oder es ist eine Fehlspitze
tag, auf = K.tage[0], K.auf[K.tage[0]]
for faktor, spitze, soll in ((1, 0, "5m"), (1, 0.5, "5m"), (4, 0, "erzeugt"), (1, 3, "erzeugt")):
    fein = np.array([[auf + 300 * i, 100, 100.5, 99.5, 100] for i in range(78)]) * [1, *[faktor] * 4]
    fein[40, 2] += spitze
    T1 = {s: np.array([[t, 100, 100.5, 99.5, 100, 1e6] for t in K.tage]) for s in ("^GSPC", "AAA")}
    v = Kurse(Uhr(auf), T1, fuenf={"AAA": {tag: fein}}).verlauf("AAA", 0)
    assert v.echt == soll and max(v.preise) == 100.5 and min(v.preise) == 99.5, (faktor, spitze, v.echt)
print("OK 2: erzeugte Verläufe treffen Eröffnung, Hoch, Tief und Schluss exakt, Feiertage und halbe Tage stimmen")

# ------------------------------------------------------------------ 3 Broker
WL = [{"t212_ticker": "AAA_US_EQ", "yf_symbol": "AAA", "name": "Test A", "market": "US"},
      {"t212_ticker": "BBB_US_EQ", "yf_symbol": "BBB", "name": "Test B", "market": "US"}]
TAGE = [dt.date(2025, 3, d).toordinal() for d in (3, 4, 5, 6, 7)]


def markt(kerzen, **mehr):
    """Kleiner Markt: kerzen = [(o, h, l, c), …] für AAA, dazu ein ruhiger Titel. EUR/USD fest 1,25."""
    a = np.array([[t, *k, 1e6] for t, k in zip(TAGE, kerzen)], dtype=float)
    ruhig = np.array([[t, 50, 50, 50, 50, 1e6] for t in TAGE], dtype=float)
    fx = np.array([[t, 1.25, 1.25, 1.25, 1.25, 0] for t in TAGE], dtype=float)
    u = Uhr(ny("2025-03-03", 10))
    k = Kurse(u, {"^GSPC": ruhig, "AAA": a, "BBB": ruhig, "EURUSD=X": fx}, preise_strecken=False)
    return u, k, Broker(u, k, WL, kapital=1000.0, **mehr)


def linie(k, tag_nr, *punkte):
    """Legt den Verlauf eines Tages fest: Kurse gleichmäßig über den Tag verteilt."""
    T = k.titel["AAA"]
    x = np.interp(np.arange(312), np.linspace(0, 311, len(punkte)), punkte).reshape(78, 4)
    k._umbau[("AAA", T.tage[tag_nr])] = Tagesverlauf(T.auf[tag_nr], x, "test")
    k._strecke.clear()


ruhe = [(100, 100, 100, 100)] * 5
# Marktorder: halbe Spanne 2 und Rutscher 5 Basispunkte, Gebühr 0,15 %, Umrechnung mit 1,25
u, k, br = markt(ruhe)
br.nimm_order("MARKET", "AAA_US_EQ", 2)
u.sleep(5); br.bis(u.jetzt)
soll = 2 * 100 * 1.0007 / 1.25
assert abs(br.bargeld - (1000 - soll * 1.0015)) < 1e-9 and br.pos["AAA_US_EQ"].menge == 2
# Verkaufs-Stop reserviert die Stücke, zweiter Verkauf wird abgelehnt, nach dem Storno geht er
stop = br.nimm_order("STOP", "AAA_US_EQ", -2, stop=95.0, gueltig="GOOD_TILL_CANCEL")
assert fehlercode(lambda: br.nimm_order("MARKET", "AAA_US_EQ", -2)) == "selling-equity-not-owned"
br.storniere(stop.id)
assert fehlercode(lambda: br.nimm_order("MARKET", "AAA_US_EQ", -2)) == "selling-equity-not-owned"      # Freigabe dauert kurz
u.sleep(3)
br.nimm_order("MARKET", "AAA_US_EQ", -2)
u.sleep(3); br.bis(u.jetzt)
assert not br.pos and abs(br.episoden[0].pnl - (br.bargeld - 1000)) < 1e-9 and br.bargeld < 1000
assert fehlercode(lambda: br.nimm_order("MARKET", "AAA_US_EQ", -1)) == "selling-equity-not-owned"
assert fehlercode(lambda: br.nimm_order("MARKET", "AAA_US_EQ", 100)) == "insufficient-free-for-stocks-buy"
assert fehlercode(lambda: br.nimm_order("MARKET", "AAA_US_EQ", 0.0124)) == "min-quantity-exceeded"       # unter 1 €
assert fehlercode(lambda: br.nimm_order("MARKET", "AAA_US_EQ", 1.23456)) == "quantity-precision-mismatch"
assert br.nimm_order("MARKET", "AAA_US_EQ", 1.2345).id                                                    # vier Stellen sind erlaubt
# Limit: erst wenn der Kurs weit genug fällt, nie teurer. DAY verfällt um Mitternacht New York
u, k, br = markt([(100, 100, 90, 100)] + ruhe[1:])
linie(k, 0, 100, 100, 90, 100)
o = br.nimm_order("LIMIT", "AAA_US_EQ", 1, limit=95.0)
u.stelle(ny("2025-03-03", 11)); br.bis(u.jetzt)
assert o.status == "NEW"
u.stelle(ny("2025-03-03", 16)); br.bis(u.jetzt)
assert o.status == "FILLED" and o.schnitt <= 95.0 and o.schnitt > 94.9
o = br.nimm_order("LIMIT", "AAA_US_EQ", 1, limit=50.0)
u.stelle(ny("2025-03-04", 23)); br.bis(u.jetzt)
assert o.id in br.offen                                                       # nach Börsenschluss gesendet: gilt für Dienstag
u.stelle(ny("2025-03-05", 1)); br.bis(u.jetzt)
assert o.status == "CANCELLED"
# Nachts gesendete Marktorder wartet auf die Eröffnung. Kurslücke unter den Stop: Ausführung zur Eröffnung, nicht zum Stop
u, k, br = markt([(100, 100, 100, 100), (100, 100, 100, 100), (80, 80, 80, 80), (80, 80, 80, 80), (80, 80, 80, 80)])
u.stelle(ny("2025-03-03", 20))
o = br.nimm_order("MARKET", "AAA_US_EQ", 1)
u.stelle(ny("2025-03-04", 9, 29)); br.bis(u.jetzt)
assert o.status == "NEW"
u.stelle(ny("2025-03-04", 9, 31)); br.bis(u.jetzt)
assert o.status == "FILLED" and o.fills[0].ts == ny("2025-03-04", 9, 30)
s = br.nimm_order("STOP", "AAA_US_EQ", -1, stop=95.0, gueltig="GOOD_TILL_CANCEL")
u.stelle(ny("2025-03-05", 9, 30) + 0.2); br.bis(u.jetzt)
br.storniere(s.id)                                                            # Stop wird gerade ausgeführt: Storno wirkt nicht mehr
assert s.ausgeloest and s.id in br.offen
u.stelle(ny("2025-03-05", 9, 31)); br.bis(u.jetzt)
assert s.status == "FILLED" and 79.9 < s.schnitt < 80.0, s                    # nicht 95!
print("OK 3: Broker: Gebühr, Spanne, Währung, Limit, Stop mit Kurslücke, Warteschlange nachts, reservierte Stücke, Verfall")

# ------------------------------------------------------------------ 4 HTTP-Schnittstelle mit dem echten Client
u, k, br = markt(ruhe)
with Zeitersatz(u, {id(httpx): umgebung._ModulErsatz(httpx, Client=lambda *a, **kw: httpx.Client(*a, transport=httpx.MockTransport(br.http), **kw))}):
    c = m.trading212_client.Trading212Client("x", "y", BASIS_URL)
    assert c.get_account_cash().total == 1000.0 and c.get_account_currency() == "EUR"
    assert "minTradeQuantity" not in br.instrumente[0]                            # fehlt auch in der echten API
    assert Broker(u, k, WL, bruchteile=True).instrumente[0]["minTradeQuantity"] == 0.0001
    r = c.place_limit_order("AAA_US_EQ", 1.5, 101.0)
    assert r.order_id == str(max(br.orders)) and r.raw["side"] == "BUY" and r.raw["type"] == "LIMIT"
    assert r.raw["createdAt"].endswith("+02:00") and "filledValue" not in r.raw   # Antworten tragen Ortszeit, die Historie UTC
    u.sleep(3)
    pos = c.get_position("AAA_US_EQ")
    assert pos.quantity == 1.5 and abs(pos.average_price - 100.07) < 1e-6
    st = c.place_stop_order("AAA_US_EQ", -1.5, 97.0)
    assert [x["id"] for x in c.get_open_orders()] == [int(st.order_id)] and br.offen[int(st.order_id)].verfall is None
    try:
        c.place_market_order("AAA_US_EQ", -1.5)
        raise AssertionError("Verkauf trotz reservierter Stücke")
    except m.trading212_client.Trading212ApiError as exc:
        assert "selling-equity-not-owned" in str(exc)
    c.cancel_order(st.order_id)
    u.sleep(2)
    for methode in ("DELETE", "GET"):                                             # nicht mehr offen: 404, auch beim zweiten Storno
        status, fehler, _ = br.bearbeite(methode, f"/equity/orders/{st.order_id}", {}, {})
        assert status == 404 and fehler["type"] == "/api-errors/entity-not-found" and fehler["detail"] == "Order not found"
    v = c.place_market_order("AAA_US_EQ", -1.5)
    u.sleep(3)
    h = c.get_order_history(limit=5)["items"][0]
    assert str(h["order"]["id"]) == v.order_id and h["order"]["side"] == "SELL" and abs(h["fill"]["price"] - 99.93) < 1e-6
    assert h["order"]["createdAt"].endswith(".000Z")                              # ganze Sekunden
    assert h["fill"]["walletImpact"]["netValue"] > 0 and m.bot_engine.BotEngine._extract_fill_price(h) == h["fill"]["price"]
    # Rate-Limit: zwei Abfragen der Orderliste in derselben Sekunde -> 429 mit Zeitpunkt der Freigabe
    u.sleep(10)
    a1, a2 = (br.bearbeite("GET", "/equity/orders", {}, {}) for _ in range(2))
    assert a1[0] == 200 and a2[0] == 429 and int(a2[2]["x-ratelimit-reset"]) >= u.jetzt
print("OK 4: der echte Trading212Client arbeitet unverändert mit der nachgebauten Schnittstelle, auch Rate-Limits")

# ------------------------------------------------------------------ Künstlicher Markt für ganze Läufe
VON, BIS = "2025-02-03", "2025-02-21"
WATCHLIST = [{"t212_ticker": f"T{i}_US_EQ", "yf_symbol": f"T{i}", "name": f"Titel {i}", "market": "US"} for i in range(8)]


def kunstmarkt(bis: str = "2025-04-30") -> dict:
    """Acht Titel, die mit dem Markt steigen und zwischendurch zurückfallen. Startwert 3 gibt vier Käufe im Februar."""
    r = np.random.default_rng(3)
    tage, d = [], dt.date(2024, 1, 2)
    while d <= dt.date(2025, 4, 30):
        if d.weekday() < 5 and d != dt.date(2025, 2, 17):                         # 17.2.2025: Börsenfeiertag
            tage.append(d.toordinal())
        d += dt.timedelta(days=1)
    n = len(tage)
    index = r.normal(0.0008, 0.004, n)

    def reihe(start, rendite, spanne):
        c = start * np.exp(np.cumsum(rendite))
        o = np.concatenate([[start], c[:-1]]) * (1 + r.normal(0, 0.003, n))
        h, l = np.maximum(o, c) * (1 + abs(r.normal(0, spanne, n))), np.minimum(o, c) * (1 - abs(r.normal(0, spanne, n)))
        return np.column_stack([tage, o, h, l, c, np.full(n, 1e6)])
    out = {"^GSPC": reihe(5000, index, 0.003), "EURUSD=X": reihe(1.05, r.normal(0, 0.004, n), 0.002)}
    for i in range(8):
        out[f"T{i}"] = reihe(60 + 20 * i, index + r.normal(0.0012, 0.021, n), 0.012)
    ende = dt.date.fromisoformat(bis).toordinal()
    return {s: a[a[:, 0] <= ende] for s, a in out.items()}


nummer = [0]


def replay(takt=600, tage=None, vorher=None, **mehr):
    """Ein ganzer Lauf des echten Bots. Durchlauf alle 5 oder 10 Minuten statt jede Minute, damit der Test schnell bleibt."""
    nummer[0] += 1
    plan = dict(von=VON, bis=BIS, ordner=str(TMP / f"lauf{nummer[0]}"), einstellungen={"poll_interval_seconds": takt}, bruchteile=True)
    plan["einstellungen"].update(mehr.pop("einstellungen", {}))
    r = Replay(Plan(**{**plan, **mehr}), daten={"tage": tage or kunstmarkt()}, watchlist=WATCHLIST)
    if vorher:
        vorher(r)
    try:
        return r, r.laufe()
    finally:
        r.protokoll.schliessen()                       # auch wenn ein Lauf mit Absicht abbricht (Teil 10)


def schwere(e) -> set:
    return {v["regel"] for v in e["verstoesse"] if v["schwere"] == "hoch"}


# ------------------------------------------------------------------ 5 Ganzer Lauf
netz = socket.create_connection
r1, e1 = replay(takt=300, bis="2025-02-28")
assert len(e1["trades"]) == 4 and e1["abbruch"] is None and r1.neustarts == 0, e1["trades"]      # 3 Trades: numpy-Fehler 28681
assert not schwere(e1), e1["verstoesse"]                                          # ohne Störung kein schwerer Verstoß
fertig = [t for t in e1["trades"] if not t["offen"]]
assert abs(sum(t["pnl_eur"] for t in fertig) - (r1.broker.bargeld - 1000 + sum(-f.eur for p in r1.broker._offene_episode.values()
                                                                             for f in p.fills))) < 1e-3
assert all(t["journal_pnl"] is not None for t in fertig) and len(e1["konto"]) == 19          # 20 Werktage, 1 Feiertag
assert not any(o["zeit"].startswith("2025-02-17") for o in e1["orders"])                      # Feiertag: keine Order
assert socket.create_connection is netz                                           # Netzsperre wieder aufgehoben
(_, kurz), (_, e2), (_, e3) = replay(), replay(), replay(startwert=1)
assert kurz["fingerabdruck"] == e2["fingerabdruck"] and kurz["trades"] == e2["trades"] and kurz["konto"] == e2["konto"]
assert e3["fingerabdruck"] != kurz["fingerabdruck"]                               # anderer Startwert, andere Tagesverläufe
print(f"OK 5: ganzer Lauf mit dem echten Bot ({len(e1['trades'])} Trades), zweimal gerechnet gleich, kein schwerer Verstoß")

# ------------------------------------------------------------------ 6 Abkürzungen ändern nichts
_, lang = replay(gedaechtnis=False)
assert kurz["fingerabdruck"] == lang["fingerabdruck"]
print("OK 6: das Gedächtnis für Bewertungen ändert keine einzige Order")

# ------------------------------------------------------------------ 7 Zukunftsblick
stichtag, mittag = "2025-02-13", ny("2025-02-13", 12)
_, ab = replay(bis=stichtag, tage=kunstmarkt(stichtag))                          # Kurse enden mit dem Stichtag
davor = orders_bis(kurz, ny(stichtag, 17))
assert len(davor) >= 3 and davor == orders_bis(ab, ny(stichtag, 17)), (len(davor), len(orders_bis(ab, 9e18)))
_, anders = replay(zukunft_anders_ab=mittag)                                      # ab mittags läuft alles anders weiter
assert orders_bis(kurz, mittag) == orders_bis(anders, mittag) and kurz["fingerabdruck"] != anders["fingerabdruck"]
k1, k2 = Kurse(Uhr(mittag), kunstmarkt()), Kurse(Uhr(mittag), kunstmarkt())
for s in k2.titel:
    k2.schock(s, mittag + 20, 1.3)
for sym in ("T1", "^GSPC"):
    x, y = k1.fetch_candles(sym, "1d", "1y"), k2.fetch_candles(sym, "1d", "1y")
    pd.testing.assert_frame_equal(x, y)
    voll = k1.titel[sym].werte[k1.titel[sym].tage.index(dt.date.fromisoformat(stichtag).toordinal())]
    assert x.index[-1].date().isoformat() == stichtag and x["volume"].iloc[-1] < voll[4]       # laufende Kerze ist unfertig
    assert x["high"].iloc[-1] <= voll[1] and x["low"].iloc[-1] >= voll[2]
    pd.testing.assert_frame_equal(k1.fetch_candles(sym, "5m", "1d"), k2.fetch_candles(sym, "5m", "1d"))
print("OK 7: Zukunftsblick: abgeschnittene oder veränderte Zukunft ändert keine Order davor")

# ------------------------------------------------------------------ 8 Der Prüfer findet eingebaute Fehler
Guard, Client, Risiko, Engine = m.broker_stop.BrokerStopGuard, m.trading212_client.Trading212Client, m.risk_manager.RiskManager, m.bot_engine.BotEngine


def mit_fehler(klasse, name, ersatz, **mehr) -> set:
    """Baut absichtlich einen Fehler in den Bot ein (nur für diesen Lauf)."""
    echt = getattr(klasse, name)
    setattr(klasse, name, ersatz(echt))
    try:
        return {v["regel"] for v in replay(bis="2025-02-14", **mehr)[1]["verstoesse"]}
    finally:
        setattr(klasse, name, echt)


def groesse_mal_drei(echt):
    def f(self, **k):
        s = echt(self, **k)
        s.quantity = round(s.quantity * 3, 3)
        return s
    return f


def kauft_doppelt(echt):
    def f(self, ticker, menge, preis, *a, **k):
        echt(self, ticker, menge, preis, *a, **k)
        return echt(self, ticker, menge, preis, *a, **k)
    return f


assert "position_ohne_stop" in mit_fehler(Guard, "sync", lambda echt: lambda self, *a, **k: "ok")
assert "risiko_zu_hoch" in mit_fehler(Risiko, "calculate_swing_position_size", groesse_mal_drei)
assert "doppelte_order" in mit_fehler(Client, "place_limit_order", kauft_doppelt)
assert "kauf_trotz_marktfilter" in mit_fehler(Engine, "_swing_regime_ok", lambda echt: lambda self, *a: (True, "immer an"),
                                              tage={**kunstmarkt(), "^GSPC": kunstmarkt()["^GSPC"] * [1, *[-1] * 4, 1] + [0, *[12000] * 4, 0]})
assert "ausnahme" in mit_fehler(Risiko, "check_daily_drawdown", lambda echt: lambda self, eq: 1 / 0)
luecke = kunstmarkt()                                          # Fehlt im Archiv ein Tag, kauft der Bot nicht „auf alten Daten“
luecke["T7"] = luecke["T7"][luecke["T7"][:, 0] != dt.date(2025, 2, 11).toordinal()]
_, el = replay(tage=luecke)
am_12 = [t for t in el["trades"] if t["titel"] == "T7" and t["ts_ein"] < ny("2025-02-12", 16)]
assert bool(am_12) != hasattr(Engine, "_swing_veraltet"), am_12       # Seit PR #26 kauft der Bot ohne die Kerze vom Vortag gar nicht
assert "kauf_auf_alten_daten" not in {v["regel"] for v in el["verstoesse"]}, el["verstoesse"]
m.config.env_settings.t212_api_key = "echt"                    # Schlüssel, die der Bot erst nach dem Laden bekam: kein Start
try:
    replay(bis="2025-02-04")
    raise AssertionError("Der Replay lief mit Zugangsdaten")
except RuntimeError as exc:
    assert "Zugangsdaten" in str(exc), exc
finally:
    m.config.env_settings.t212_api_key = ""
print("OK 8: der Prüfer meldet eingebaute Fehler (kein Stop, zu viel Risiko, doppelter Kauf, Marktfilter, Programmfehler)")

# ------------------------------------------------------------------ 9 Neustart und Störungen


def neustart_mit_position(r, datei_kaputt=False):
    def aus():
        assert r.broker.pos and r.laeuft
        if datei_kaputt:
            (r.daten / "broker_stops.json").write_text("{")
        raise Neustart(1800, "Test")
    r.uhr.wecker(kurz["trades"][0]["ts_ein"] + 7200, aus)


r9, e9 = replay(vorher=neustart_mit_position)
assert r9.neustarts == 1 and not schwere(e9), e9["verstoesse"]                    # Journal und Stop überleben den Neustart
assert [t["titel"] for t in e9["trades"]][:1] == [t["titel"] for t in kurz["trades"]][:1]
starts = []


def merkt_start(echt):
    """Ein Bot, der wie in app/main.py zwischen Programmstart (auto) und Knopf unterscheidet"""
    def f(self, auto=False):
        starts.append(auto)
        return echt(self, auto=auto) if "auto" in inspect.signature(echt).parameters else echt(self)
    return f


def notaus_mit_position(r):
    neustart_mit_position(r)
    r.uhr.wecker(kurz["trades"][0]["ts_ein"] + 10800, lambda: r.engine.kill(liquidate_all=False))


mit_fehler(Engine, "start", merkt_start, vorher=notaus_mit_position)
assert starts == [True, True, False], starts                   # Programmstart, nach dem Absturz von selbst, nach dem Notfall-Knopf von Hand
p9, gesunken = r9.pruefer, lambda: sum(v["regel"] == "stop_gesunken" for v in r9.pruefer.verstoesse)
for stop, split, soll in ((59.14, None, 0), (5.92, 10, 0), (5.92, None, 0), (5.80, None, 1)):      # Nach 1:10 ist 5,92 kein tieferer Stop, 5,80 schon
    if split:
        for haken in r9.broker.bei_split:                      # so ruft ihn der Broker bei einem Aktiensplit
            haken("T9_US_EQ", split)
    p9.bei_order(Order(id=1, ticker="T9_US_EQ", sym="T9", art="STOP", menge=-1.0, erstellt=0.0, wirksam=0.0, stop=stop), None)
    assert gesunken() == soll, (stop, gesunken())
# Zusammenlegung 10:1: Aus dem auf Cent gerundeten Stop 133,98 darf 1.339,76 werden (genau waren es 133,976), 1.339,60 wäre gesunken
for tk, stop, soll in (("T10_US_EQ", 1339.76, 1), ("T11_US_EQ", 1339.60, 2)):
    for kurs in (133.98, stop):
        p9.bei_order(Order(id=1, ticker=tk, sym="T", art="STOP", menge=-1.0, erstellt=0.0, wirksam=0.0, stop=kurs), None)
        if kurs == 133.98:
            p9.bei_split(tk, 0.1)
    assert gesunken() == soll, (tk, gesunken())


def blind(regel: str, dauer, meldung) -> bool:
    """Ein Verstoß, der `dauer` Minuten anhielt. `meldung` Minuten nach seinem Beginn sagte der Bot, dass er Trading 212 nicht erreicht."""
    t, alt = r9.uhr.jetzt, list(r9.melder.liste)
    r9.melder.liste[:] = [] if meldung is None else [(t + 60 * meldung, "Trading212-Bot: API-Fehler", "keine Antwort (seit 3 Versuchen in Folge)")]
    v = dict(regel=regel, ts=t + 300, ts_beginn=t, titel="BLIND_US_EQ", dauer_min=dauer)
    try:
        return p9._gemeldet(v, t - 900, t + 300 + 60 * (dauer or 0) + 900)
    finally:
        r9.melder.liste[:] = alt


assert blind("menge_ungleich", 18, 15) and blind("position_ohne_stop", 9, 4)       # Ausfall gemeldet, gleich danach stimmte alles wieder
assert not blind("menge_ungleich", 40, 15)                      # 25 Minuten nach der letzten Meldung immer noch falsch: selbst nicht bemerkt
assert not blind("menge_ungleich", 18, None) and not blind("doppelte_order", None, 4)       # nichts gesagt, oder der Ausfall ist keine Ausrede
# Kill-Switch: Der Bot verlangt, equity_guard.json zu löschen. Setzt ein Mensch nur „halted“ auf false, darf er sich wieder sperren
for art, soll in (("halted", 0), ("datei", 1)):
    waechter = r9.daten / "equity_guard.json"
    waechter.write_text('{"halted": true}')
    r9.gib_kill_frei(art)
    waechter.write_text('{"halted": true}')                    # so sieht es aus, wenn sich der Bot gleich wieder sperrt
    p9._pruefe_freigabe(r9.broker.eigenkapital())
    assert sum(v["regel"] == "freigabe_wirkungslos" for v in p9.verstoesse) == soll, art


def teilverkauf(halten=False, offen=False, fehler=1.0, split=1, nummern=True) -> tuple[list[dict], int]:
    """Kauf: 1 Stück zu 100 $. Ein Mensch verkauft 0,4 davon zu 101 $, später der Bot den Rest zu 95 $. Der Wechselkurs ist jedes Mal anders.
    halten: Der Rest ist noch da. offen: Den zweiten Verkauf hat der Bot noch nicht eingetragen. fehler: um so viel ist der zweite Kurs im
    Journal falsch. split: Aktiensplit zwischen den Verkäufen. Zurück: Verstöße und Anzahl der Einträge, die der Prüfer erledigt hat."""
    p, t, tk, g = Pruefer(r9), r9.uhr.jetzt, "TEIL_US_EQ", r9.broker.gebuehr
    fills, zeilen = [], []
    for ts, nr, menge, preis, fx in ((t - 100, 1, 1.0, 100.0, 1.10), (t - 50, 2, -0.4, 101.0, 1.12), (t + 50, 3, -0.6 * split, 95.0 / split, 1.05)):
        eur = -menge * preis / fx
        if nr < 3 or not halten:
            fills.append(Fill(ts, nr, tk, menge, preis, preis, fx, eur - abs(eur) * g, abs(eur) * g))
        if nr > 1:                                             # so rechnet der Bot: alles zum Wechselkurs vom Tag des Verkaufs
            ein, aus = 100.0 if nr == 2 else 100.0 / split, preis if nr == 2 else preis * fehler
            einsatz = -menge * ein / fx
            gewinn = -menge * (aus - ein) / fx - 2 * g * einsatz
            wann = dt.datetime.fromtimestamp(ts + 5, dt.timezone.utc).isoformat()
            verkauf = (aus, "closed", gewinn, gewinn / einsatz * 100, str(nr) if nummern else None, "broker", wann)
            zeilen.append((tk, "T1", -menge, "", ein, "1", *(verkauf if nr == 2 or not (halten or offen) else (None, "open", *[None] * 5))))
    r9.broker.episoden.append(Episode(tk, "T1", t - 100, None if halten else t + 50, fills))
    if split != 1:
        p.bei_split(tk, split)
    pfad = TMP / f"teilverkauf{len(r9.broker.episoden)}.db"
    m.journal.Journal(pfad)
    p._con = sqlite3.connect(pfad)
    p._con.row_factory = sqlite3.Row
    p._con.executemany("INSERT INTO trades (ticker, yf_symbol, quantity, entry_time, entry_price, t212_entry_order_id, exit_price, status, pnl_abs, pnl_pct, "
                       "t212_exit_order_id, exit_price_source, exit_time) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", zeilen)
    for _ in range(2):                                         # beim zweiten Mal darf nichts mehr dazukommen
        p._lies_journal()
    p._con.close()
    return p.verstoesse, len(p._geprueft)


# Zum selben Kauf stehen zwei Einträge im Journal: Sie zählen zusammen, jeder mit dem Wechselkurs seines Verkaufs
assert teilverkauf(halten=True) == teilverkauf(offen=True) == ([], 0)             # erst wenn alles verkauft und eingetragen ist
for mehr in ({}, {"split": 10}, {"nummern": False}):
    (v,), fertig = teilverkauf(**mehr)
    assert fertig == 2 and v["regel"] == "gewinn_ohne_waehrung" and "Verkaufskurs" not in v["text"] and "Stückzahl" not in v["text"], v
    assert abs(v["diff_eur"] + 1.9547) < 1e-3 and abs(v["diff_eur"] - v["waehrung_eur"]) < 1e-3 and "2 Einträge" in v["text"], v
(v,), _ = teilverkauf(fehler=1.03)
assert v["regel"] == "gewinn_falsch" and abs(v["kurs_eur"] - 0.6 * 95 * 0.03 / 1.05) < 1e-3, v       # ein falscher Kurs fällt weiter auf
rk, _ = replay(vorher=lambda r: neustart_mit_position(r, True), bis="2025-02-14")
assert any("broker_stops.json" in x["text"] for x in rk.protokoll.letzte), "Die kaputte Datei kam nicht beim Bot an"
for art in ("antwort_verloren", "gemischt"):
    st = dict(bis="2025-02-14", stoerung={"art": art, "startwert": 5}, nachlauf_tage=4)
    (ra, a), (rb, b2) = replay(**st), replay(**st)
    assert a["fingerabdruck"] == b2["fingerabdruck"] and a["verstoesse"] == b2["verstoesse"]    # Störungen sind wiederholbar
    assert sum(a["stoerungen"]["ausgeloest"].values()) > 0
assert set(stoerungen._MISCHBAR) < set(stoerungen.ARTEN)
# Stürzt der Replay selbst in einem von vielen Läufen ab, zählen die anderen trotzdem
schalter = SimpleNamespace(app=None, bruchteile=True, von=cli.VON, bis=cli.BIS_STOERUNG, kapital=1000.0, spanne=4.0, rutscher=5.0, setze=[], gegen=None)
text, _ = cli.schreibe_stoerung(schalter, TMP, {"code": "Test", "annahmen": "keine", "laeufe": 3, "rechner": umgebung.rechner_stand()},
                                [{**a, "name": "gemischt-5"}, {"name": "gemischt-6", "fehler": "ValueError: Test", "spur": "Zeile 1"}])
assert "Zwischenstand: 2 von 3" in text and f"Gerechnet mit Python {sys.version.split()[0]}, numpy {np.__version__}" in text
assert "| gemischt | 1 |" in text and "1 von 2 Läufen" in text and "ValueError" in (TMP / "abstuerze.txt").read_text(encoding="utf-8"), text
print("OK 9: Neustart mit offener Position übersteht der Bot, Störungen sind mit demselben Startwert genau wiederholbar")

# ------------------------------------------------------------------ 10 Schreibsperre für den Ordner des Bots
gesehen, spur = [], m.ordner / "data" / "replay_test_darf_nie_entstehen.json"


def schreibt_heimlich(abfangen: bool):
    """Ein Bot-Stand, der an der Umleitung vorbei in sein echtes data/ schreibt, so wie ein Pfad über Path(__file__)."""
    def einbauen(echt):
        def f(self, eq):
            gesehen.append((m.config.DATA_DIR, m.config.JOURNAL_DB_FILE.parent))
            try:
                pathlib.Path(str(spur)).write_text("{}")
            except OSError:
                if not abfangen:
                    raise
            return echt(self, eq)
        return f
    return einbauen


for abfangen in (False, True):                                 # auch wenn der Bot den Fehler selbst abfängt, zählt der Lauf nicht
    try:
        mit_fehler(Risiko, "check_daily_drawdown", schreibt_heimlich(abfangen))
        raise AssertionError("Der Bot durfte in seinen eigenen Ordner schreiben")
    except umgebung.SchreibenGesperrt as exc:
        assert "replay_test_darf_nie_entstehen" in str(exc), exc
assert not spur.exists() and gesehen and all(str(a) == str(b) and str(a).startswith(str(TMP)) for a, b in gesehen)     # DATA_DIR ist umgelenkt
unten = m.ordner / "data" / "replay" / "x"
with umgebung.schreibsperre(m.ordner, unten):
    (TMP / "frei.txt").write_text("ok")                        # woanders darf jeder schreiben
    assert (m.ordner / "settings.json").read_text(encoding="utf-8") and umgebung.sqlite3.connect(":memory:")       # Lesen ist erlaubt
    adresse, da = spur.as_uri(), m.ordner / "settings.json"
    lies_nur = umgebung.sqlite3.connect(f"{(TMP / 'x.db').as_uri()}?mode=memory", uri=True)
    lies_nur.close()
    for versuch in (lambda: open(spur, "w"), lambda: spur.open("ab"), lambda: (TMP / "frei.txt").rename(spur), lambda: spur.unlink(),
                    lambda: umgebung.sqlite3.connect(spur), lambda: spur.with_suffix("").mkdir(), lambda: open(TMP / ".env"),
                    lambda: open(TMP / ".env.alt"), lambda: open(TMP / "uebungskonto.env"),
                    lambda: umgebung.sqlite3.connect(adresse, uri=True), lambda: umgebung.sqlite3.connect(adresse + "?mode=rwc", uri=True),
                    lambda: shutil.copy2(TMP / "frei.txt", spur), lambda: shutil.copy(TMP / "frei.txt", spur),
                    lambda: shutil.move(shutil.copy2(TMP / "frei.txt", TMP / "weg.txt"), spur), lambda: os.utime(da), lambda: os.chmod(da, 0o600),
                    lambda: shutil.copy2(TMP / ".env", TMP / "kopie.txt"), lambda: os.system("echo"),
                    lambda: subprocess.run([sys.executable, "-c", "pass"]),
                    *([lambda: open("\\\\?\\" + str(spur), "w")] if os.name == "nt" else [])):
        try:
            versuch()
            raise AssertionError("Zugriff war erlaubt")
        except umgebung.SchreibenGesperrt:
            pass
    try:
        open(unten / "bericht.md", "w")                        # der Ausgabe-Ordner ist frei, er fehlt hier nur
        raise AssertionError("Ordner gibt es doch?")
    except FileNotFoundError:
        pass
    umgebung._SPERRE["versucht"].clear()
assert (TMP / "frei.txt").exists() and umgebung._SPERRE["ordner"] is None
assert umgebung.numpy_fehlerhaft() is False or sys.version_info >= (3, 14)       # der numpy-Fehler 28681 braucht Python 3.14
with umgebung.ohne_netz():
    for anfrage in (lambda: umgebung.socket.create_connection(("127.0.0.1", 9)), lambda: umgebung.httpx.get("http://127.0.0.1:9"),
                    lambda: curl_cffi.requests.get("http://127.0.0.1:9")):                  # curl_cffi: So fragt yfinance bei Yahoo an
        try:
            anfrage()
            raise AssertionError("Der Bot kam ins Netz")
        except umgebung.NetzGesperrt:
            pass
(TMP / "bot" / "app").mkdir(parents=True)                      # auch schon beim Laden darf ein Bot nicht ins Netz
(TMP / "bot" / "app" / "__init__.py").touch()
(TMP / "bot" / "app" / "bot_engine.py").write_text('import socket\nsocket.create_connection(("127.0.0.1", 9))\n')
laden = subprocess.run([sys.executable, "-c", f"from sim.replay import umgebung; umgebung.lade_app({str(TMP / 'bot')!r})"],
                       cwd=m.ordner, capture_output=True, encoding="utf-8", errors="replace")
assert "NetzGesperrt" in laden.stderr, laden.stderr
print("OK 10: der Bot kann im Replay nicht in seinen eigenen Ordner schreiben, keine .env lesen und nicht ins Netz, data/ ist umgelenkt")

shutil.rmtree(TMP, ignore_errors=True)          # nur nach bestandenem Test, sonst bleibt der Ordner zum Nachsehen liegen
print(f"\nAlle Replay-Tests bestanden ({time.time() - T_START:.0f} s)")
