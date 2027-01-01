"""Tests: Stellen im Swing-Teil, an denen direkt Geld hängt und an denen bisher kein Test einen Fehler bemerkt hätte.

Fortsetzung von test_bot_luecken_3.py. Ein Werkzeug hat 12.445 kleine Fehler in den Bot eingebaut (gemeinsam/wissen/mutationstests.md). Die Abläufe
hier gehören zu denen, die an einer Stelle mit Geld saßen und keinem Test auffielen: Engine, Stop im Markt, Tagesverlust und Client. Die für den
ETF-Modus stehen in test_etf_luecken_3.py. Der letzte Satz jedes Tests sagt, was sonst passiert.
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_4.py             alle Tests
        python tests/test_bot_luecken_4.py test_03     nur Tests, deren Name so beginnt"""
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import sys

from bot_hilfen import MELDUNGEN, alle, frisch, geschlossen, trade
from test_bot_luecken import AAA, eintragen, mensch, minuten, position, verkauft


# ================================================================ Der Mensch hat seine Stückzahl gerundet eingetragen
# Die Regel dazu: BotEngine._stop_stornieren. Solange der Stop des Bots im Markt liegt, sind dessen Stücke sicher noch da, außer der Mensch hat gerade
# so viele verkauft und danach seine Datei gespeichert. Ob seine Zahl zum Depot passt, entscheidet BotEngine._rundung.
def nach_dem_verkauf_von_hand(seine: float, eingetragen: float):
    """Der Bot hält 1,5 Stück, der Mensch `seine`, in seiner Datei steht `eingetragen`. Er verkauft 1,5 in der App (meint also die des Bots) und speichert
    die Datei noch einmal. Die Historie zeigt das erst nach zweieinhalb Minuten, und der Kurs liegt jetzt knapp unter dem Stop des Bots."""
    frisch()
    b, e = position(1.5, seine)
    eintragen(e, {AAA: eingetragen})
    minuten(e, 15)
    b.historie_nach_s = 150.0
    mensch(b, -1.5)
    eintragen(e, {AAA: eingetragen})
    b.titel[AAA]["kurs"] = 94.9
    return b, e


def test_01_der_mensch_hat_seine_zahl_aufgerundet():
    """Der Mensch hält 5,123456 Stück und trägt 5,13 ein. Er verkauft in der App die des Bots, und der Kurs fällt unter den Stop, bevor die Historie das
    zeigt. Was jetzt noch im Depot liegt, gehört dem Menschen. Das gilt auch für den Kill-Switch und auch, wenn er 5,1 statt 5,06 oder 5 statt 4,996
    einträgt. Sonst verkaufte der Bot von den Stücken des Menschen noch einmal so viele, wie er selbst hatte."""
    for seine, eingetragen in ((5.123456, 5.13), (5.123456, 5.124), (5.06, 5.1), (4.996, 5.0)):
        b, e = nach_dem_verkauf_von_hand(seine, eingetragen)
        minuten(e, 8)
        assert not verkauft(b) and b.menge(AAA) == seine, (eingetragen, verkauft(b), b.depot, MELDUNGEN)
        assert trade(e, AAA) is None and geschlossen(e)[0]["exit_price"] == 100.0, "ausgetragen zum Kurs, den der Mensch bekommen hat"

        b, e = nach_dem_verkauf_von_hand(seine, eingetragen)
        antwort = e.kill()
        assert not verkauft(b) and b.menge(AAA) == seine, (eingetragen, verkauft(b), b.depot, antwort)


def test_02_eine_zu_hohe_zahl_haelt_den_stop_nicht_auf():
    """Gegenprobe: Der Mensch hält 40 Stück und verkauft 2 davon. In der Datei lässt er 40 stehen und speichert sie noch einmal. Im Depot liegen jetzt 39,5,
    seine und die des Bots zusammen. So weit rundet niemand, seine Zahl stimmt nicht mehr. Der Kurs fällt unter den Stop, und die Historie schweigt: Der
    Bot verkauft seine 1,5 sofort. Sonst wartete er bis zu zehn Minuten, und so lange läge kein Stop im Markt."""
    b, e = position(1.5, 40.0)
    minuten(e, 15)
    b.historie_nach_s = 3600.0
    mensch(b, -2.0)
    eintragen(e, {AAA: 40.0})
    b.titel[AAA]["kurs"] = 94.9
    minuten(e, 1)
    assert verkauft(b) == [1.5] and b.menge(AAA) == 38.0 and trade(e, AAA) is None, (verkauft(b), b.depot, MELDUNGEN)


if __name__ == "__main__":
    alle({name: fn for name, fn in globals().items() if name.startswith(tuple(sys.argv[1:]) or "test_")},
         "Stellen mit Geld, an denen kein Test einen Fehler bemerkt hätte")
