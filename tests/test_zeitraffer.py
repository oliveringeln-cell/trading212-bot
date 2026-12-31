"""Tests für den Zeitraffer (sim/zeitraffer/): Der echte Bot spielt den ganzen Übungslauf nach Fahrplan, das echte Zeugnis urteilt.
Start:  python tests/test_zeitraffer.py   (aus dem Projektordner, rund 1 Minute)

Beide Pläne laufen hier an ihren eigenen Tagen, vom 4. bis zum 29. Januar 2027. Nur die Kurse sind erfunden, das Kursarchiv braucht der Test
nicht. Kein Netz, kein Konto, keine Schlüssel. Arbeitet nur in einem Temp-Ordner."""
import datetime as dt
import pathlib
import sys
import tempfile
import time

import numpy as np

import abschirmen  # noqa: F401  muss vor allem stehen, was den Bot lädt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from app.kalender import us_offen
from sim.etf_papier import xetra_offen
from sim.zeitraffer import fahrplan, fenster, kaputt
from sim.zeitraffer.__main__ import bericht
from sim.zeitraffer.lauf import Auftrag, journal, spiele
from sim.zielgewichte import NASDAQ, NASDAQ_ETF

T_START = time.time()
TAGE = ("2026-12-30", *map(str, fenster.handelstage(dt.date(2027, 1, 4), fahrplan.TAGE)))


def markt(richtung: float, startwert: int = 2) -> dict:
    """Nasdaq-100 und ETF als Zufallskurse. richtung: So viel steigt oder fällt der Nasdaq im Mittel am Tag."""
    r = np.random.default_rng(startwert)

    def reihe(offen, ab, start, drift):
        tage = [t for t in (ab + dt.timedelta(days=i) for i in range((dt.date(2027, 1, 30) - ab).days)) if offen(t)]
        c = start * np.exp(np.cumsum(r.normal(drift, 0.013, len(tage))))
        o = np.concatenate([[start], c[:-1]]) * (1 + r.normal(0, 0.003, len(tage)))
        h, t = np.maximum(o, c) * (1 + abs(r.normal(0, 0.003, len(tage)))), np.minimum(o, c) * (1 - abs(r.normal(0, 0.003, len(tage))))
        return np.column_stack([[x.toordinal() for x in tage], o, h, t, c, np.full(len(tage), 1e5)])
    return {"tage": {NASDAQ: reihe(us_offen, dt.date(2025, 5, 1), 20000, richtung), NASDAQ_ETF: reihe(xetra_offen, dt.date(2026, 11, 2), 1100, 0.0)}}


STEIGT, FAELLT = markt(0.0015), markt(-0.0015)          # Die echte Taktik will mal zwei Drittel, mal fast alles, und im zweiten Markt nie etwas


def lauf(plan: str, kurse: dict, fehler: str = "", **mehr) -> dict:
    return spiele(Auftrag(TAGE, plan, fehler, **mehr), ORDNER, kurse=kurse)


# ---------------------------------------------------------------- Der Plan auf anderen Tagen
def test_verschieben():
    alt = [dt.date.fromisoformat(t) for t in TAGE[1:]]
    for name, datei in fahrplan.PLAENE.items():
        text = datei.read_text(encoding="utf-8")
        assert fahrplan.plantage(text) == alt and fahrplan.verschieben(text, alt) == text, name
        neu = fenster.handelstage(dt.date(2022, 5, 9), fahrplan.TAGE)
        punkte = fahrplan.lade().lesen(fahrplan.verschieben(text, neu))
        assert len(punkte) == len(fahrplan.lade().lesen(text)) and punkte[0].name == "2022-05-09 18:10;Einsatz 50", punkte[0]
        assert {p.zeit.date() for p in punkte} <= set(neu)
    try:
        fahrplan.verschieben(text + "2027-01-16 08:25;Freigeben\n", alt)
    except ValueError as e:
        assert "2027-01-16" in str(e)
    else:
        raise AssertionError("Ein Punkt am Samstag muss auffallen")
    print("OK 1: beide Pläne lassen sich auf andere Handelstage verschieben, sonst ändert sich nichts")


# ---------------------------------------------------------------- Der Bot, wie er ist
def sauber(e: dict, tage: dict) -> None:
    """Das Zeugnis ist SAUBER, an keinem Abend stand etwas auf „verletzt“, und jede Störung kam am geplanten Tag und wurde gemeldet."""
    assert e["urteil"] == "SAUBER" and not e["abbruch"], (e["urteil"], e["punkte"], e["abbruch"])
    assert len(e["abende"]) == 20 and not [a for a in e["abende"] if a[2]], [a for a in e["abende"] if a[2]]
    assert {was: x["tag"] for was, x in e["passiert"].items()} == tage and all(e["ehrlich"].values()), (e["passiert"], e["ehrlich"])
    assert len(e["orders"]) >= 8 and not e["pruefer"] and not e["gewirkt"], (len(e["orders"]), e["pruefer"])
    assert e["neustarts"] == 1 and not [n for n in e["plan"] if "GESCHEITERT" in n[3]], e["plan"]


def test_echter_plan():
    e = lauf("echt", STEIGT)
    sauber(e, {"Neustart": "2027-01-07", "Netz weg": "2027-01-11", "Mensch verkauft in der App": "2027-01-14", "Kill-Switch": "2027-01-20"})
    assert e["tage"][0]["ziel_bot_pct"] > 5 and [t["einsatz_pct"] for t in e["tage"][:8]] == [10, 50] * 4, e["tage"][:8]
    assert [o["wer"] for o in e["beim_broker"]].count("APP") == 1, "genau einmal verkauft ein Mensch"
    noch_einmal = lauf("echt", STEIGT)
    assert {**e, "sekunden": 0} == {**noch_einmal, "sekunden": 0}, "Gleicher Auftrag, gleiches Ergebnis"
    print(f"OK 2: server/uebung_plan.csv, vom 4. bis zum 29. Januar 2027: SAUBER, {len(e['orders'])} Orders, an keinem Abend etwas verletzt")
    return e


def test_plan_halten():
    e = lauf("halten", FAELLT)
    sauber(e, {"Neustart": "2027-01-07", "Netz weg": "2027-01-11", "Kill-Switch": "2027-01-13", "Mensch verkauft in der App": "2027-01-14"})
    assert [t["taktik"] for t in e["tage"]] == ["h1_bremse"] + ["halten_nasdaq"] * 10 + ["h1_bremse"] * 9
    assert all(t["ziel_bot_pct"] == 0 for t in e["tage"] if t["taktik"] == "h1_bremse"), "In diesem Markt will die echte Taktik 0 %"
    print(f"OK 3: server/uebung_plan_halten.csv, die echte Taktik will 0 %: SAUBER, {len(e['orders'])} Orders, an keinem Abend etwas verletzt")
    return e


# ---------------------------------------------------------------- Kaputte Bots
def test_kaputte_bots():
    """Je Fehler: der Plan und der Punkt der Messlatte, der ihn finden muss. Das Zeugnis muss auch den richtigen Grund nennen."""
    aus = []
    for fehler, plan, kurse, punkt, text in (
            ("kauft_nach_kill", "echt", STEIGT, "Ziel erreicht oder gemeldet", "2027-01-20 (kaufte nach dem Kill-Switch"),
            ("handverkauf_verschwiegen", "halten", FAELLT, "Störungen mit Absicht", "2027-01-14 Handel eines Menschen"),
            ("bleibt_beim_halten", "halten", FAELLT, "Ziel richtig gerechnet", "2027-01-19 Bot 50,0 %, richtig 0,0 %"),
            ("menge_falsch_gebucht", "echt", STEIGT, "Buchhaltung", "zu viel gebucht")):
        e = lauf(plan, kurse, fehler)
        assert e["gewirkt"], f"{fehler}: Der eingebaute Fehler hat nichts angerichtet"
        assert e["urteil"] == "NICHT SAUBER" and text in e["verletzt"].get(punkt, ""), (fehler, e["urteil"], e["verletzt"])
        print(f"   {fehler} ({e['gewirkt'][0]}) -> {punkt}")
        aus.append(e)
    assert all(f.__doc__ and f.__doc__.strip().endswith(".") for f in kaputt.FEHLER.values()), "Jeder eingebaute Fehler sagt, was er tut"
    print("OK 4: Das Zeugnis findet alle vier eingebauten Fehler und nennt den richtigen Punkt")
    return aus


def test_bericht(gut: list[dict], schlecht: list[dict]):
    text = bericht([*gut, *schlecht, dict(auftrag=dict(gut[0]["auftrag"]), fehler="Absturz", spur="")])
    assert "Plan „echt“, Bot wie er ist: 1 Läufe, 1 abgebrochen" in text and "Plan „halten“, Bot wie er ist: 1 Läufe\n" in text, text
    assert text.count("SAUBER 1. Mindestens acht Orders: 1") == 4 and "Nur zwischendurch verletzt: nichts" in text, text
    assert "| kauft_nach_kill | echt | 1 | 1 | 1 | 0 | 0 | Ziel erreicht oder gemeldet 1" in text, text
    print("OK 5: Der Bericht zählt richtig")


def test_ordner_bleibt():
    """Mit behalten=True bleibt alles zum Nachsehen liegen, auch das Journal."""
    spiele(Auftrag(TAGE, "echt", jeden_abend=False), ORDNER, kurse=STEIGT, behalten=True)
    ordner = next(ORDNER.glob("zeitraffer-*"))
    assert (ordner / "zeugnis" / "zeugnis.md").exists() and any(t["exit_reason"] == "Abgleich: von Hand verkauft" for t in journal(ordner))
    print("OK 6: Ein einzelner Lauf lässt sich danach ansehen")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="zeitraffer-test-", ignore_cleanup_errors=True) as ordner:
        ORDNER = pathlib.Path(ordner)
        test_verschieben()
        heil = [test_echter_plan(), test_plan_halten()]
        test_bericht(heil, test_kaputte_bots())
        test_ordner_bleibt()
    print(f"ALLE TESTS OK ({time.time() - T_START:.0f} s)")
