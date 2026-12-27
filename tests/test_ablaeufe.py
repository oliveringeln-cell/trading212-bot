"""Tests ganzer Ablaeufe: Kauf, Stop, Verkauf, Absturz, Neustart, Netzausfall. Jeder Test stellt einen Ablauf nach, bei dem
der Bot vorher doppelt gekauft, eine Position vergessen oder zu viel verkauft hat (Funde aus der Pruefung von PR #8).
Echter Client, echte Engine, nur Trading 212 ist nachgebaut (tests/nachbau_t212.py). Kein Netz, kein Konto.
Start:  python tests/test_ablaeufe.py             alle Tests
        python tests/test_ablaeufe.py test_n01    nur Tests, deren Name so beginnt"""
import sys

from nachbau_t212 import (A, B, KURS, MELDUNGEN, SET, WL, Absturz, Uhr, be, bot, broker, gesperrt, im_journal, journal, kerzen,
                          letzter_trade, tick)

NUR_A = WL[:1]                                        # Watchlist mit nur einem Titel


# ================================================================ Gegenprobe
def test_n00_normalfall():
    """Kaufen, halten, verkaufen ohne jede Stoerung. Das muss mit jeder Schutzregel weiter funktionieren."""
    b = broker(); e, o = bot(b)
    for _ in range(3):
        assert tick(e) == "ok"
    assert [x["type"] for x in b.orders] == ["LIMIT", "STOP"], b.orders
    assert im_journal(e) == b.bestand(A) > 0 and not gesperrt(o)
    t = journal(e)[0]
    b.kurs[A] = t["stop_loss"] - 0.01
    for _ in range(3):
        tick(e)
    assert b.bestand(A) == 0 and len(b.verkaeufe()) == 1
    assert [x["ticker"] for x in journal(e)] == [B] and im_journal(e, B) == b.bestand(B), "danach darf der naechste Titel kommen"
    assert len(b.stops()) == 1 and not gesperrt(o)
    print("OK N0: Normalfall: 1 Kauf, 1 Stop im Markt, 1 Verkauf, Journal und Broker gleich, dann der naechste Titel")


# ================================================================ N1) HTTP 408
def test_n01_http_408_ist_keine_ablehnung():
    """Trading 212 antwortet auf eine Order mit 408 (Zeit abgelaufen), hat sie aber angelegt."""
    b = broker(); e, o = bot(b)
    b.bei_post = lambda x: "408" if len(b.posts) == 1 else None
    tick(e)
    assert len(b.kaeufe()) == 1, f"{len(b.kaeufe())} Kauf-Orders: nach der Limit-Order ging noch eine Marktorder raus"
    assert im_journal(e) == b.bestand(A) > 0, "der Kauf ist angekommen und gehoert ins Journal"

    b = broker(); e, o = bot(b, settings={**SET, "entry_order_type": "market"})
    b.bei_post = lambda x: "408" if x["type"] == "MARKET" else None
    for _ in range(3):
        tick(e)
    assert len(b.kaeufe()) == 1 and im_journal(e) == b.bestand(A) > 0, "auch im Marktorder-Modus nur ein Kauf"
    print("OK N1: 408 gilt als unklar -> beim Broker nachsehen, nie eine zweite Order")


if __name__ == "__main__":
    wahl = sys.argv[1:]
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn) and (not wahl or any(name.startswith(w) for w in wahl)):
            fn()
    print("ALLE ABLAUF-TESTS BESTANDEN")
