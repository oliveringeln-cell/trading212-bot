"""Tests fuer die Tagesmeldung (app/tagesbericht.py, Waechter in app/main.py).
Gezeigt wird: genau eine Nachricht am Tag, keine am Feiertag, keine doppelte nach einem Neustart, eine deutliche Warnung, wenn der
letzte Durchlauf aelter als 15 Minuten ist, keine Betraege im Text, und der Waechter in app/main.py legt keine Engine an.
Kein Netzwerk, kein Konto, kein Bot-Start. Arbeitet nur in einem Temp-Ordner.
Start:  python tests/test_tagesbericht.py   (aus dem Projektordner, venv aktiv)"""
import os, pathlib, sys, tempfile
from datetime import datetime, timedelta, timezone
for k in list(os.environ):
    if k.upper().startswith(("T212_", "ENABLE_LIVE", "DASHBOARD_", "PUSH_URL")):
        del os.environ[k]
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import tagesbericht as tb
from app.config import DEFAULT_SETTINGS

BERLIN = tb.BERLIN
TMP = pathlib.Path(tempfile.mkdtemp(prefix="tagesbericht_")).resolve()


def zeit(tag: str, hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{tag}T{hhmm}:00").replace(tzinfo=BERLIN)


class Uhr:
    def __init__(self, t): self.t = t
    def __call__(self): return self.t


def gesund(jetzt):
    snap = {"status": "RUNNING", "last_loop_at": (jetzt - timedelta(minutes=1)).astimezone(timezone.utc).isoformat(),
            "last_error": None, "account_cash": {"total": 1100.0, "free": 100.0}}
    engine = {"angelegt": True, "thread_lebt": True, "ruhe_grund": "", "sperr_text": None, "kill_fehler": None}
    return snap, engine


def waechter(datei, settings, uhr, daten=None):
    gesendet = []
    def standard(_s):
        snap, engine = gesund(uhr())
        return snap, engine, [], None
    w = tb.Waechter(datei, lambda: settings, daten or standard, uhr=uhr, senden=lambda t, x: gesendet.append((t, x)))
    return w, gesendet


SWING = {**DEFAULT_SETTINGS, "strategy_mode": "swing", "tagesbericht_enabled": True}
ETF = {**DEFAULT_SETTINGS, "strategy_mode": "etf", "tagesbericht_enabled": True}

# 0 Standard aus
assert DEFAULT_SETTINGS["tagesbericht_enabled"] is False
w, gesendet = waechter(TMP / "aus.json", {**SWING, "tagesbericht_enabled": False}, Uhr(zeit("2027-01-05", "23:00")))
assert not w.pruefen() and not gesendet
print("OK 0: Schalter steht standardmäßig aus, dann keine Meldung")

# 1 Genau eine Nachricht am Tag (Swing, Dienstag 2027-01-05)
uhr = Uhr(zeit("2027-01-05", "22:14"))
w, gesendet = waechter(TMP / "swing.json", SWING, uhr)
assert not w.pruefen(), "vor 22:15 nichts"
uhr.t = zeit("2027-01-05", "22:15")
assert w.pruefen() and len(gesendet) == 1
for m in range(1, 100):
    uhr.t = zeit("2027-01-05", "22:15") + timedelta(minutes=m)
    w.pruefen()
assert len(gesendet) == 1, gesendet
assert gesendet[0][0] == "Trading212-Bot: Tagesmeldung, alles normal", gesendet[0]
uhr.t = zeit("2027-01-06", "22:16")
assert w.pruefen() and len(gesendet) == 2, "nächster Handelstag wieder eine"
print("OK 1: genau eine Nachricht am Tag, ab 22:15 im Swing-Modus")

# 2 ETF-Modus: 17:45, Xetra-Kalender
uhr = Uhr(zeit("2027-01-05", "17:44"))
w, gesendet = waechter(TMP / "etf.json", ETF, uhr)
assert not w.pruefen()
uhr.t = zeit("2027-01-05", "17:45")
assert w.pruefen() and len(gesendet) == 1
print("OK 2: ETF-Modus meldet ab 17:45")

# 3 Keine am Feiertag und am Wochenende
for tag, s in (("2027-01-01", SWING), ("2027-01-01", ETF), ("2027-01-18", SWING), ("2026-12-31", ETF), ("2027-01-09", SWING),
               ("2027-03-26", ETF)):
    w, gesendet = waechter(TMP / f"frei_{tag}_{s['strategy_mode']}.json", s, Uhr(zeit(tag, "23:30")))
    assert not w.pruefen() and not gesendet, (tag, s["strategy_mode"])
# Martin Luther King Day: US zu, Xetra offen
w, gesendet = waechter(TMP / "mlk_etf.json", ETF, Uhr(zeit("2027-01-18", "18:00")))
assert w.pruefen() and len(gesendet) == 1
print("OK 3: keine Meldung an Feiertagen und Wochenenden, Kalender je Modus")

# 4 Keine doppelte nach einem Neustart (neuer Waechter, gleiche Datei)
datei = TMP / "neustart.json"
uhr = Uhr(zeit("2027-01-05", "22:20"))
w1, g1 = waechter(datei, SWING, uhr)
assert w1.pruefen() and len(g1) == 1
w2, g2 = waechter(datei, SWING, uhr)          # Programm neu gestartet
for m in range(0, 60, 5):
    uhr.t = zeit("2027-01-05", "22:20") + timedelta(minutes=m)
    w2.pruefen()
assert not g2, g2
# Kaputte Datei: lieber keine als jede Minute eine
(TMP / "kaputt.json").write_text("{halb", encoding="utf-8")
w3, g3 = waechter(TMP / "kaputt.json", SWING, Uhr(zeit("2027-01-05", "22:30")))
for _ in range(3):
    w3.pruefen()
assert not g3
# Später Start am Tag: Meldung kommt noch
w4, g4 = waechter(TMP / "spaet.json", SWING, Uhr(zeit("2027-01-05", "23:50")))
assert w4.pruefen() and len(g4) == 1
print("OK 4: keine doppelte Meldung nach Neustart, kaputte Datei setzt aus, später Start meldet noch")

# 5 Deutliche Warnung bei altem Durchlauf, hängendem oder totem Thread
jetzt = zeit("2027-01-05", "22:15")
snap, engine = gesund(jetzt)
snap["last_loop_at"] = (jetzt - timedelta(minutes=16)).astimezone(timezone.utc).isoformat()
titel, text = tb.bericht(jetzt, SWING, snap, engine, [], None)
assert "WARNUNG" in titel and "16 Minuten" in titel and text.startswith("WARNUNG"), (titel, text)
snap["last_loop_at"] = (jetzt - timedelta(minutes=14)).astimezone(timezone.utc).isoformat()
titel, _ = tb.bericht(jetzt, SWING, snap, engine, [], None)
assert "WARNUNG" not in titel, titel
titel, _ = tb.bericht(jetzt, SWING, snap, {**engine, "thread_lebt": False}, [], None)
assert "WARNUNG" in titel and "Handels-Thread" in titel, titel
titel, _ = tb.bericht(jetzt, SWING, {**snap, "last_loop_at": None}, {"angelegt": False}, [], None)
assert "WARNUNG" in titel and "nicht angelegt" in titel, titel
titel, text = tb.bericht(jetzt, SWING, snap, {**engine, "sperr_text": "Kauf AAPL_US_EQ unklar"}, [], None)
assert "WARNUNG" in titel and "gesperrt" in titel and "AAPL_US_EQ" in text, (titel, text)
print("OK 5: deutliche Warnung ab 15 Minuten ohne Durchlauf, bei totem Thread, fehlender Engine, Kaufsperre")

# 6 Inhalt: Orders von heute, Ergebnis in Prozent, ETF-Stand, keine Betraege
trades = [
    {"ticker": "AAPL_US_EQ", "entry_time": "2026-10-01T15:00:00+00:00", "exit_time": "2026-10-10T15:00:00+00:00",
     "status": "closed", "pnl_abs": 50.0, "exit_reason": "TP"},
    {"ticker": "MSFT_US_EQ", "entry_time": jetzt.astimezone(timezone.utc).isoformat(), "exit_time": None, "status": "open",
     "pnl_abs": None, "exit_reason": None},
]
snap, engine = gesund(jetzt)
snap["last_error"] = "insufficient funds: Risiko=12.50 von 4321.00 EUR"
etf = {"taktik": "h1_bremse", "grund": "zwei von drei Dritteln über dem Schnitt", "etfs": [
    {"etf": "SXRV.DE", "ticker": "SXRVd_EQ", "ziel_pct": 33.3, "ist_pct": 32.9}], "unterwegs": [], "hindernis": None}
titel, text = tb.bericht(jetzt, ETF, snap, engine, trades, etf)
assert "Kauf MSFT_US_EQ" in text and "AAPL" not in text.split("Heute:")[1].split("\n")[0], text
assert "+4.8 %" in text, text                 # 50 / (1100 - 50)
assert "Ziel 33.3 %, jetzt 32.9 %" in text and "zwei von drei" in text, text
assert "4321" not in text and "12.50" not in text and "1100" not in text and "EUR" not in text, text
assert "WARNUNG" not in titel
titel, text = tb.bericht(jetzt, SWING, snap, engine, [], None)
assert "Heute keine Orders" in text and "noch kein Trade" in text and "ETF" not in text, text
etf["unterwegs"] = [{"art": "kauf", "ticker": "SXRVd_EQ"}]
titel, _ = tb.bericht(jetzt, ETF, snap, engine, [], etf)
assert "WARNUNG" in titel and "ungeklärt" in titel, titel
print("OK 6: Orders von heute, Ergebnis in Prozent, ETF-Ziel und Anteil, keine Beträge")

# 7 Fehler beim Datensammeln: trotzdem eine Meldung, als Warnung
def kaputt(_s): raise RuntimeError("Datenbank weg")
w, gesendet = waechter(TMP / "fehler.json", SWING, Uhr(zeit("2027-01-05", "22:30")), daten=kaputt)
assert w.pruefen() and len(gesendet) == 1 and "WARNUNG" in gesendet[0][0]
print("OK 7: Bericht nicht erstellbar -> Warnung statt Schweigen")

# 8 Waechter in app/main.py: liest nur, legt ohne Schluessel keine Engine an
import app.bot_engine as be
import app.main as m
m.env_settings.t212_api_key = m.env_settings.t212_api_secret = ""
be.JOURNAL_DB_FILE = TMP / "journal.db"
m._engine = m._client = m._nur_journal = None
snap, info, trades, etf = m._tagesbericht_daten(SWING)
assert m._engine is None and info["angelegt"] is False and trades == [] and etf is None
titel, _ = tb.bericht(zeit("2027-01-05", "22:15"), SWING, snap, info, trades, etf)
assert "WARNUNG" in titel and "nicht angelegt" in titel
snap, info, trades, etf = m._tagesbericht_daten(ETF)
assert etf is not None and etf["hindernis"], etf
(TMP / "kaputt_journal").mkdir()
be.JOURNAL_DB_FILE = TMP / "kaputt_journal" / "journal.db"
(be.JOURNAL_DB_FILE).write_bytes(b"kaputt" * 1000)
m._nur_journal = None
snap, info, trades, etf = m._tagesbericht_daten(SWING)
assert info.get("journal_fehler") and trades == []
assert m._waechter.datei.name == "tagesbericht.json"
print("OK 8: Wächter in main.py legt keine Engine an, kaputtes Journal wird gemeldet")
print("ALLE TESTS OK")
