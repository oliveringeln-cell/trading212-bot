"""Der Status des Übungs-Bots auf dem Server darf keinen Kontostand zeigen (server/uebung_status.py). Kein Netz, kein Konto.
Start:  python tests/test_server_status.py"""
import contextlib
import importlib.util
import io
import json
import pathlib
import re
import sys
import tempfile

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
from app.config import DEFAULT_SETTINGS
from app.risk_manager import RiskManager

spec = importlib.util.spec_from_file_location("uebung_status", WURZEL / "server" / "uebung_status.py")
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


def test_1_kontostand_verdeckt():
    """Der Kaufgrund kommt hier aus dem Bot selbst: Ändert dort jemand den Text, schlägt dieser Test an."""
    kaufgrund = RiskManager(dict(DEFAULT_SETTINGS)).calculate_swing_position_size(
        equity=4321.0, free_cash=1234.5, entry_price=154.31, stop_price=148.68, take_profit_price=170.0, fx_rate=0.8).reason
    grenzen = re.findall(r"Grenze ([\d.]+)", kaufgrund)
    assert "von 4321.00 = 32.41" in kaufgrund and len(grenzen) == 2, kaufgrund
    for text, geheim, bleibt in ((kaufgrund, ["4321", "32.41", *grenzen], ["Risiko=0.75%", "FX 0.8000"]),
                                 ("Eigenkapital 4321.00 (Hoch 4800.00, Abstand 10.0 %)", ["4321", "4800"], ["Abstand 10.0 %"]),
                                 ("Kontostand: 4.321,00 EUR, Startwert 4300", ["4.321", "4300"], ["EUR"])):
        zeigt = status.ohne_kontostand(text)
        assert not [g for g in geheim if g in zeigt] and all(b in zeigt for b in bleibt), (zeigt, geheim, bleibt)
    for text in ("ETF-Ziel 17%: Nasdaq 110: SMA50 drueber, SMA150 drunter", "3.33333 Stück zu 1500.60 | Kurs aus: broker", None):
        assert status.ohne_kontostand(text) == str(text), "Kurse und Stückzahlen bleiben lesbar"
    print("OK 1: Der Kontostand steht in keiner Zeile des Status, auch nicht im Kaufgrund einer Aktie")


def test_2_bargeld_im_plan():
    plan = {"ziel": {"SXRV.DE": 0.3}, "bargeld": 4321.0, "absicht": {"stueck": 1.5, "bargeld": 4321.0}, "notverkauf": [{"bargeld": 4321.0, "ticker": "X"}]}
    zeigt = status.ohne_bargeld(plan)
    assert "4321" not in str(zeigt) and zeigt["absicht"] == {"stueck": 1.5} and zeigt["notverkauf"] == [{"ticker": "X"}], zeigt
    print("OK 2: Das Bargeld fehlt im Plan des Tages, auch in den Orders darin")


def test_3_die_ganze_ausgabe():
    """Alle Dateien zusammen, mit dem Kontostand an jeder Stelle, an der er vorkommt: auch im geplanten Kauf in order_unklar.json."""
    grund = "Limit-Order | Risiko=0.75% von 4321.00 = 32.41; Risiko/Aktie=4.8723 -> 1.5393 Stk (Cash-Grenze 7.9956, Positions-Grenze 3.2305), FX 0.8000"
    echt, status.DATEN = status.DATEN, pathlib.Path(tempfile.mkdtemp())
    try:
        for name, inhalt in {"etf_modus.json": {"ziel": {"SXRV.DE": 0.3}, "bargeld": 4321.0, "absicht": {"bargeld": 4321.0, "stueck": 1.5}},
                             "order_unklar.json": {"gesperrt": True, "ticker": "AAPL_US_EQ", "kauf": {"menge": 1.53, "plan": {"entry_reason": grund}}},
                             "equity_guard.json": {"halted": False, "hoch": 4321.0}}.items():
            (status.DATEN / name).write_text(json.dumps(inhalt), encoding="utf-8")
        (status.DATEN / "notifications.jsonl").write_text(json.dumps({"ts": 1.0, "title": "NOT-AUS", "message": "Eigenkapital 4321.00"}), encoding="utf-8")
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            status.daten(8)
        text = ausgabe.getvalue()
        assert not [g for g in ("4321", "32.41", "7.9956", "3.2305") if g in text], text
        assert all(b in text for b in ("AAPL_US_EQ", "1.53", "Not-Aus: False", "NOT-AUS", '"stueck": 1.5')), text
        (status.DATEN / "order_unklar.json").unlink()
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            status.daten(0)
        assert "Kaufsperre: keine" in ausgabe.getvalue(), ausgabe.getvalue()
    finally:
        status.DATEN = echt
    print("OK 3: Auch die Kaufsperre nennt keinen Kontostand")


if __name__ == "__main__":
    test_1_kontostand_verdeckt()
    test_2_bargeld_im_plan()
    test_3_die_ganze_ausgabe()
    print("ALLE TESTS BESTANDEN")
