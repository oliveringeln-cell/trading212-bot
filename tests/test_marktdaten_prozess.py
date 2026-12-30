"""Tests fuer den Kursabruf in einem eigenen Prozess (app/market_data.py). Kein Netzwerk: Statt Yahoo laeuft im
Nebenprozess eine nachgestellte Antwort.
Start:  python tests/test_marktdaten_prozess.py   (aus dem Projektordner, venv aktiv)

Wichtig: Unter Windows und macOS laedt jeder Nebenprozess diese Datei neu. Deshalb stehen die Ersatz-Funktionen ganz
oben, und alles, was etwas startet, steht hinter `if __name__ == "__main__":`.

Die Zeitlimits sind grosszuegig: Auf einem voll ausgelasteten Rechner dauert allein der Prozessstart ueber 15 s
(gemessen am 2026-12-27). Haengt der Abruf wirklich, schlagen die Tests trotzdem an, nur spaeter."""
import os, pathlib, sys, time
from datetime import timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.market_data as md


def senden(kanal, inhalt):
    (kanal.put if hasattr(kanal, "put") else kanal.send)(inhalt)      # alte Fassung: Queue, neue: Pipe


def grosse_antwort(symbol, timeframe, lookback, kanal):
    n = 50_000                                                        # rund 2 MB, passt in keinen Zwischenspeicher
    senden(kanal, ("ok", pd.DataFrame({k: range(n) for k in ("open", "high", "low", "close", "volume")})))


def ein_jahr_tageskerzen(symbol, timeframe, lookback, kanal):
    idx = pd.date_range("2025-01-01", periods=253, tz="America/New_York")
    senden(kanal, ("ok", pd.DataFrame({k: [1.5] * 253 for k in ("open", "high", "low", "close", "volume")}, index=idx)))


def haengt(symbol, timeframe, lookback, kanal):
    time.sleep(60)


def stirbt(symbol, timeframe, lookback, kanal):
    os._exit(3)                                                       # wie ein Absturz tief in einer Bibliothek


def fehler(symbol, timeframe, lookback, kanal):
    senden(kanal, ("error", md.MarketDataError("Symbol unbekannt")))


def viele_termine(symbol, kanal):
    heute = pd.Timestamp.now().date()
    senden(kanal, ("ok", [heute + timedelta(days=1 + i % 900) for i in range(200_000)]))


def abruf(ersatz, timeout=30):
    md._download_worker = ersatz
    t0 = time.monotonic()
    try:
        return md.fetch_candles("TEST", "1d", "1y", timeout_seconds=timeout), time.monotonic() - t0
    except md.MarketDataError as exc:
        return exc, time.monotonic() - t0


def test_01_grosse_antwort_haengt_nicht():
    df, dauer = abruf(grosse_antwort, timeout=90)
    assert isinstance(df, pd.DataFrame), f"nach {dauer:.0f} s: {df}"
    assert len(df) == 50_000
    print(f"OK 1: 2-MB-Antwort kommt an ({dauer:.1f} s), vorher sah sie wie ein Timeout aus")


def test_02_ein_jahr_tageskerzen():
    df, dauer = abruf(ein_jahr_tageskerzen, timeout=90)
    assert isinstance(df, pd.DataFrame) and len(df) == 253, f"nach {dauer:.0f} s: {df}"
    print(f"OK 2: ein Jahr Tageskerzen (so viel laedt der Bot je Titel) kommt an ({dauer:.1f} s)")


def test_03_haengender_abruf_wird_abgebrochen():
    exc, dauer = abruf(haengt, timeout=8)
    assert isinstance(exc, md.MarketDataError) and "abgebrochen" in str(exc) and dauer < 60, (exc, dauer)
    print(f"OK 3: haengender Abruf nach {dauer:.1f} s abgebrochen")


def test_04_abgestuerzter_abruf_faellt_sofort_auf():
    exc, dauer = abruf(stirbt, timeout=60)
    assert isinstance(exc, md.MarketDataError) and dauer < 30, (exc, dauer)
    print(f"OK 4: Nebenprozess stirbt -> Fehler nach {dauer:.1f} s statt nach dem vollen Zeitlimit")


def test_05_fehlertext_kommt_durch():
    exc, _ = abruf(fehler)
    assert isinstance(exc, md.MarketDataError) and str(exc) == "Symbol unbekannt", exc
    print("OK 5: Fehlertext aus dem Nebenprozess kommt an")


def test_06_quartalstermine_mit_grosser_antwort():
    md._earnings_worker = viele_termine
    try:
        termin = md.fetch_next_earnings("TEST", timeout_seconds=90)
    except md.MarketDataError as exc:
        termin = exc
    assert termin == pd.Timestamp.now().date() + timedelta(days=1), termin
    print("OK 6: Quartalstermine: gleiche Falle, gleiche Loesung")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ALLE TESTS ZUM KURSABRUF BESTANDEN")
