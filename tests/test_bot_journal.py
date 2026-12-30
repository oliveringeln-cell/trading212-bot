"""Tests: Das Trading-Journal. Gewinn und Verlust, Gebuehren, Wiedereinstiegs-Zeiten, Auswertung.
Journal im Temp-Ordner, simulierte Uhr (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_journal.py   (aus dem Projektordner, venv aktiv)"""
import csv
import io
import sqlite3
from datetime import datetime, timezone

from bot_hilfen import BERLIN, UHR, alle, jo, nah, neuer_ordner

AAA, BBB = "AAA_US_EQ", "BBB_US_EQ"


def journal() -> jo.Journal:
    return jo.Journal(neuer_ordner() / "journal.db")


def rein(j, ticker=AAA, menge=2.0, kurs=100.0, stop=95.0, grund="Swing-Pullback: Test", **k) -> int:
    return j.log_entry(ticker=ticker, yf_symbol=ticker[:3], quantity=menge, entry_price=kurs, entry_reason=grund, stop_loss=stop,
                       take_profit=140.0, t212_entry_order_id="K1", **k)


def raus(j, nr, kurs, grund="Stop-Loss", **k) -> float:
    return j.log_exit(nr, exit_price=kurs, exit_reason=grund, t212_exit_order_id="V1", **k)


def zeile(j, nr) -> dict:
    return next(dict(t) for t in j.get_trades() if t["id"] == nr)


# ================================================================ Eintragen und Austragen
def test_01_kauf_eintragen():
    """Ein Kauf steht mit allen Angaben im Journal und gilt als offen"""
    j = journal()
    nr = rein(j, signal_price=99.5, atr_at_entry=2.5, data_age_min=4.0, initial_stop_loss=94.0)
    t = zeile(j, nr)
    assert (t["ticker"], t["yf_symbol"], t["quantity"], t["entry_price"], t["status"]) == (AAA, "AAA", 2.0, 100.0, "open")
    assert (t["stop_loss"], t["initial_stop_loss"], t["take_profit"], t["t212_entry_order_id"]) == (95.0, 94.0, 140.0, "K1")
    assert (t["signal_price"], t["atr_at_entry"], t["data_age_min"]) == (99.5, 2.5, 4.0)
    assert t["max_price"] == t["min_price"] == 100.0 and t["entry_time"].startswith("2026-03-10T15:00:00")
    assert zeile(j, rein(j, BBB))["initial_stop_loss"] == 95.0, "ohne Angabe gilt der Stop als Anfangs-Stop"
    assert [t["ticker"] for t in j.get_all_open_trades()] == [AAA, BBB]


def test_02_gewinn_und_verlust():
    """Gewinn = Kursunterschied x Menge x Wechselkurs minus Gebuehr. Die Gebuehr rechnet auf den Kaufwert"""
    j = journal()
    assert raus(j, rein(j), 110.0) == 20.0
    assert raus(j, rein(j), 95.0) == -10.0
    nr = rein(j)
    # (110 - 100) x 2 x 0,8 = 16 EUR; Gebuehr 0,3 % von 160 EUR = 0,48 EUR
    assert nah(raus(j, nr, 110.0, round_trip_fee_pct=0.3, fx_rate=0.8, exit_signal_price=111.0, exit_price_source="broker"), 15.52)
    t = zeile(j, nr)
    assert nah(t["pnl_abs"], 15.52) and nah(t["pnl_pct"], 9.7) and t["exit_price"] == 110.0 and t["status"] == "closed"
    assert t["t212_exit_order_id"] == "V1" and t["exit_signal_price"] == 111.0 and t["exit_price_source"] == "broker"
    assert "0.4800€ (0.30% Rundtrip)" in t["exit_reason"] and t["exit_time"].startswith("2026-03-10T15:00:00")
    assert "Geb" not in zeile(j, 1)["exit_reason"], "ohne Gebuehr kein Gebuehren-Text"
    assert raus(j, 999, 110.0) == 0.0, "unbekannte Nummer: nichts tun"


def test_03_bester_und_schlechtester_kurs():
    """Hoechster und tiefster Kurs waehrend des Trades werden gemerkt, der Verkaufskurs zaehlt mit"""
    j = journal()
    nr = rein(j)
    for kurs in (103.0, 108.0, 97.0, 101.0):
        j.update_extremes(nr, kurs)
    assert (zeile(j, nr)["max_price"], zeile(j, nr)["min_price"]) == (108.0, 97.0)
    raus(j, nr, 101.0)
    t = zeile(j, nr)
    assert nah(t["mfe_pct"], 8.0) and nah(t["mae_pct"], -3.0) and (t["max_price"], t["min_price"]) == (108.0, 97.0)
    j.update_extremes(nr, 500.0)
    j.update_stop_loss(nr, 500.0)
    assert zeile(j, nr)["max_price"] == 108.0 and zeile(j, nr)["stop_loss"] == 95.0, "geschlossene Trades aendern sich nicht"
    nr = rein(j)
    raus(j, nr, 112.0)
    assert nah(zeile(j, nr)["mfe_pct"], 12.0) and zeile(j, nr)["mae_pct"] == 0.0 and zeile(j, nr)["max_price"] == 112.0
    nr = rein(j)
    raus(j, nr, 90.0)
    assert zeile(j, nr)["mfe_pct"] == 0.0 and nah(zeile(j, nr)["mae_pct"], -10.0) and zeile(j, nr)["min_price"] == 90.0
    nr = rein(j)                                                # alte Eintraege ohne Hoch und Tief
    with j._connect() as c:
        c.execute("UPDATE trades SET max_price=NULL, min_price=NULL WHERE id=?", (nr,))
        c.commit()
    raus(j, nr, 104.0)
    assert nah(zeile(j, nr)["mfe_pct"], 4.0) and zeile(j, nr)["mae_pct"] == 0.0
    nr = rein(j, kurs=0.0)                                      # Kaufkurs 0: nicht durch 0 teilen
    assert raus(j, nr, 5.0, round_trip_fee_pct=0.3) == 10.0 and zeile(j, nr)["pnl_pct"] == 0.0 and zeile(j, nr)["mfe_pct"] is None
    assert zeile(j, nr)["mae_pct"] is None


def test_04_stop_nachziehen():
    """Ein nachgezogener Stop wird gespeichert, der Anfangs-Stop bleibt erhalten"""
    j = journal()
    a, b = rein(j), rein(j, BBB)
    j.update_stop_loss(a, 99.0)
    assert (zeile(j, a)["stop_loss"], zeile(j, a)["initial_stop_loss"]) == (99.0, 95.0) and zeile(j, b)["stop_loss"] == 95.0


def test_05_offene_trades_finden():
    """Offene Trades je Titel: der neueste offene zaehlt, geschlossene nie"""
    j = journal()
    assert j.get_open_trade_for_ticker(AAA) is None and j.get_all_open_trades() == []
    alt, neu, fremd = rein(j), rein(j), rein(j, BBB)
    assert j.get_open_trade_for_ticker(AAA)["id"] == neu
    raus(j, neu, 100.0)
    assert j.get_open_trade_for_ticker(AAA)["id"] == alt
    raus(j, alt, 100.0)
    assert j.get_open_trade_for_ticker(AAA) is None and [t["id"] for t in j.get_all_open_trades()] == [fremd]


def test_06_letzter_verkauf():
    """Zeitpunkt des letzten Verkaufs je Titel (fuer die Wiedereinstiegs-Sperre)"""
    j = journal()
    assert j.get_last_exit_time(AAA) is None
    nr = rein(j)
    assert j.get_last_exit_time(AAA) is None, "offener Trade zaehlt nicht"
    raus(j, nr, 100.0)
    UHR.vor(hours=5)
    raus(j, rein(j), 100.0)
    assert j.get_last_exit_time(AAA) == datetime(2026, 3, 10, 20, 0, tzinfo=timezone.utc) and j.get_last_exit_time(BBB) is None
    # Es zaehlt der spaeteste Verkauf, nicht der neueste Eintrag: Verkauft ein Mensch einen Teil, bekommt der einen eigenen Eintrag mit
    # hoeherer Nummer, und der Rest geht erst spaeter raus (Replay, `gemischt` 132).
    erster = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
    for text, soll in (("2026-03-01T10:00:00", erster), ("2026-03-11T10:00:00", datetime(2026, 3, 11, 10, tzinfo=timezone.utc)),
                       ("kaputt", erster), ("", erster)):
        with j._connect() as c:
            c.execute("UPDATE trades SET exit_time=? WHERE id=2", (text,))
            c.commit()
        assert j.get_last_exit_time(AAA) == soll, text
    with j._connect() as c:
        c.execute("UPDATE trades SET exit_time='kaputt'")
        c.commit()
    assert j.get_last_exit_time(AAA) is None, "keine lesbare Zeit"


def test_07_gewinn_von_heute():
    """Gewinn von heute: nur Verkaeufe von heute, offene Trades zaehlen nicht"""
    j = journal()
    assert j.get_today_realized_pnl() == 0.0
    raus(j, rein(j), 110.0)
    raus(j, rein(j), 98.0)
    rein(j)
    assert j.get_today_realized_pnl() == 16.0
    UHR.vor(days=1)
    assert j.get_today_realized_pnl() == 0.0
    raus(j, rein(j), 101.0)
    assert j.get_today_realized_pnl() == 2.0


# ================================================================ Auswertung
def test_08_kennzahlen():
    """Trefferquote, Durchschnitte, Profitfaktor und Erwartung je Trade stimmen"""
    j = journal()
    leer = j.get_stats()
    assert leer["total_closed_trades"] == leer["wins"] == leer["losses"] == 0 and leer["total_pnl"] == 0.0
    assert all(leer[k] is None for k in ("win_rate_pct", "avg_win", "avg_loss", "profit_factor", "expectancy_per_trade",
                                         "avg_win_loss_ratio", "breakeven_win_rate_pct"))
    raus(j, rein(j), 115.0)                                     # +30
    raus(j, rein(j), 105.0)                                     # +10
    s = j.get_stats()
    assert s["win_rate_pct"] == 100.0 and s["avg_win"] == 20.0 and s["avg_loss"] == 0.0 and s["profit_factor"] is None
    assert s["avg_win_loss_ratio"] is None and s["breakeven_win_rate_pct"] is None and s["expectancy_per_trade"] == 20.0
    raus(j, rein(j), 95.0)                                      # -10
    raus(j, rein(j), 100.0)                                     # 0 zaehlt nicht als Gewinn
    rein(j)
    s = j.get_stats()
    assert (s["total_closed_trades"], s["wins"], s["losses"], s["win_rate_pct"]) == (4, 2, 2, 50.0)
    assert (s["avg_win"], s["avg_loss"], s["avg_win_loss_ratio"], s["profit_factor"]) == (20.0, -5.0, 4.0, 4.0)
    assert s["expectancy_per_trade"] == 7.5 and s["breakeven_win_rate_pct"] == 20.0 and s["total_pnl"] == 30.0
    j = journal()
    raus(j, rein(j), 90.0)
    s = j.get_stats()
    assert (s["wins"], s["losses"], s["win_rate_pct"], s["avg_win"], s["avg_loss"]) == (0, 1, 0.0, 0.0, -20.0)
    assert s["profit_factor"] == 0.0 and s["expectancy_per_trade"] == -20.0 and s["breakeven_win_rate_pct"] is None
    j = journal()                                               # auch Cent-Betraege zaehlen
    raus(j, rein(j, menge=1.0), 100.5)
    raus(j, rein(j, menge=1.0), 99.5)
    s = j.get_stats()
    assert (s["wins"], s["losses"], s["profit_factor"]) == (1, 1, 1.0)


def test_09_auswertung_nach_gruppen():
    """Auswertung nach Einstieg, Ausstieg, Titel, Uhrzeit (deutsche Zeit) und den letzten 7 Tagen"""
    j = journal()
    UHR.stelle("2026-03-01 09:30", BERLIN)
    raus(j, rein(j, grund="Cross vor 3 Kerzen", signal_price=99.0, data_age_min=10.0), 110.0, "Take-Profit erreicht")      # +20
    UHR.stelle("2026-03-08 15:30", BERLIN)
    raus(j, rein(j), 95.0, "Stop-Loss")                                                                                    # -10
    nr = rein(j, BBB, signal_price=101.0, data_age_min=20.0)
    j.update_extremes(nr, 90.0)
    raus(j, nr, 100.001, "Swing-Exit: unter EMA10")                                                                        # ~0
    rein(j)
    UHR.stelle("2026-03-10 12:00", BERLIN)
    a = j.get_breakdowns()
    g = a["all"]
    assert (g["n"], g["wins"], g["losses"], g["avg_win"], g["avg_loss"]) == (3, 1, 1, 20.0, -10.0)
    assert nah(g["win_rate_pct"], 100 / 3) and nah(g["pnl"], 10.002) and nah(g["expectancy"], 3.334)
    assert (a["last_7_days"]["n"], a["last_7_days"]["wins"]) == (2, 0) and a["last_7_days"]["avg_win"] == 0.0
    assert {k: v["n"] for k, v in a["by_hour"].items()} == {"09:00": 1, "15:00": 2}
    assert {k: v["n"] for k, v in a["by_entry_type"].items()} == {"EMA-Cross": 1, "Swing-Pullback": 2}
    assert {k: v["n"] for k, v in a["by_exit_type"].items()} == {"Take-Profit": 1, "Stop-Loss": 1, "Trend-Exit (EMA)": 1}
    assert {k: v["n"] for k, v in a["by_ticker"].items()} == {AAA: 2, BBB: 1}
    m = a["measure"]
    assert m["n_with_measure"] == 3 and m["avg_data_age_min"] == 15.0
    assert nah(m["avg_entry_vs_signal_pct"], (1 / 99 * 100 - 1 / 101 * 100) / 2)
    assert nah(m["avg_mfe_pct"], (10 + 0 + 0.001) / 3) and nah(m["avg_mae_pct"], (0 - 5 - 10) / 3)
    assert j.get_breakdowns(since_trade_id=2)["all"]["n"] == 2 and j.get_breakdowns(since_trade_id=3)["all"]["n"] == 1
    j = journal()                                               # kleine Betraege: unter einem halben Cent gilt als null
    for gewinn in (0.5, 0.008, 0.002, -0.5, -0.008, -0.002):
        raus(j, rein(j, menge=1.0), 100.0 + gewinn)
    g = j.get_breakdowns()["all"]
    assert (g["n"], g["wins"], g["losses"]) == (6, 2, 2) and nah(g["avg_win"], 0.254) and nah(g["avg_loss"], -0.254)
    j = journal()
    for _ in range(2):                                          # verkauft vor 7,5 und vor 6,5 Tagen
        raus(j, rein(j), 101.0)
        UHR.vor(days=1)
    UHR.vor(days=5, hours=12)
    assert j.get_breakdowns()["last_7_days"]["n"] == 1 and j.get_breakdowns()["all"]["n"] == 2


def test_10_auswertung_sonderfaelle():
    """Leeres Journal, unbekannte Gruende und unlesbare Zeiten stuerzen die Auswertung nicht ab"""
    leer = journal().get_breakdowns()
    assert leer["all"] == {"n": 0, "wins": 0, "losses": 0, "win_rate_pct": None, "avg_win": 0.0, "avg_loss": 0.0,
                           "expectancy": 0.0, "pnl": 0}
    assert all(v in (0, None) for v in leer["measure"].values())
    j = journal()
    for grund, ende in (("", ""), ("EMA-Bullish", "MACD"), ("fast-EMA", "Zwangs-Exit"), ("?", "RSI hoch"), ("?", "Abgleich: x")):
        raus(j, rein(j, grund=grund), 101.0, ende)
    a = j.get_breakdowns()
    assert {k: v["n"] for k, v in a["by_entry_type"].items()} == {"sonstige": 3, "Crossover": 1, "Rueckeroberung": 1}
    assert set(a["by_exit_type"]) == {"sonstige", "MACD-Exit", "Zwangs-Exit", "RSI-Gewinnmitnahme", "Abgleich"}
    with j._connect() as c:
        c.execute("UPDATE trades SET entry_time='kaputt' WHERE id=1")
        c.commit()
    assert sum(v["n"] for v in j.get_breakdowns()["by_hour"].values()) == 4


def test_11_liste_und_export():
    """Trade-Liste (neueste zuerst, seitenweise) und CSV-Export"""
    j = journal()
    assert j.export_csv() == ""
    rein(j)
    assert len(j.export_csv().splitlines()) == 2, "Ueberschrift und ein Trade"
    for i in range(1, 5):
        rein(j, kurs=100.0 + i)
    assert [t["id"] for t in j.get_trades()] == [5, 4, 3, 2, 1] and [t["id"] for t in j.get_trades(limit=2, offset=1)] == [4, 3]
    daten = list(csv.DictReader(io.StringIO(j.export_csv())))
    assert [d["id"] for d in daten] == ["5", "4", "3", "2", "1"] and daten[0]["ticker"] == AAA and daten[0]["entry_price"] == "104.0"
    assert j.to_dict_list(j.get_trades())[0]["entry_price"] == 104.0
    for _ in range(200):
        rein(j)
    assert len(j.get_trades()) == 200 and j.get_trades()[0]["id"] == 205, "ohne Angabe die neuesten 200"


def test_12_altes_journal():
    """Ein Journal aus einer alten Version wird ergaenzt, die alten Trades bleiben erhalten"""
    pfad = neuer_ordner() / "alt.db"
    c = sqlite3.connect(pfad)
    c.execute("""CREATE TABLE trades (id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT, yf_symbol TEXT, quantity REAL, entry_time TEXT,
                 entry_price REAL, entry_reason TEXT, exit_time TEXT, exit_price REAL, exit_reason TEXT, status TEXT, stop_loss REAL,
                 take_profit REAL, pnl_abs REAL, pnl_pct REAL, t212_entry_order_id TEXT, t212_exit_order_id TEXT)""")
    c.execute("INSERT INTO trades (ticker, yf_symbol, quantity, entry_time, entry_price, status, stop_loss) "
              "VALUES ('AAA_US_EQ', 'AAA', 2, '2026-01-01T00:00:00+00:00', 100, 'open', 95)")
    c.commit()
    c.close()
    for _ in range(2):                                          # zweiter Start: nichts doppelt
        j = jo.Journal(pfad)
    assert j.get_open_trade_for_ticker(AAA)["initial_stop_loss"] is None
    assert raus(j, 1, 110.0, exit_price_source="broker") == 20.0 and nah(zeile(j, 1)["mfe_pct"], 10.0)


if __name__ == "__main__":
    alle(globals(), "Journal")
