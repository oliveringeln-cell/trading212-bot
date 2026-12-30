"""Tests: noch mehr Ablaeufe im Swing-Teil und beim Kill-Switch.

Fortsetzung von test_bot_luecken.py. Hier stehen die Ablaeufe, in denen sich eingebaute Fehler zeigen, die vorher als folgenlos galten,
und die Stellen rund um Orders, Stops, Groesse und Sperren, die noch niemand gemessen hatte (gemeinsam/wissen/mutationstests.md).
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_luecken_2.py   (aus dem Projektordner, venv aktiv)"""
from bot_hilfen import MELDUNGEN, S, UHR, alle, bot, nah, trade
from test_bot_luecken import AAA, beide, mensch, minuten, position, verkauft


# ================================================================ Der Mensch hat eigene verkauft, seine Datei stimmt noch nicht
def test_01_verkauf_geht_nicht_raus_nachdem_der_stop_storniert_ist():
    """Der Bot haelt 2, der Mensch 3. Er verkauft eine eigene, in seiner Datei steht noch 3. Der Bot startet neu, der Kurs faellt unter den Stop, und der
    Verkauf geht nicht raus. Bis eben waren die 2 des Bots fuer seinen Stop reserviert, sie sind also alle da. Das gilt auch eine Minute spaeter noch:
    Sonst verkaufte er dann nur eine und liesse die andere ohne Stop im Depot"""
    b, e, _ = beide([3.0, {AAA: 3.0}], [..., ..., ..., -1.0])
    e = bot(b, ordner=e.ordner)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("POST", "/market", "keine_verbindung", mal=2)
    minuten(e, 2)
    assert verkauft(b)[-1] == 2.0 and b.menge(AAA) == 2.0 and trade(e, AAA) is None, (verkauft(b), b.depot, MELDUNGEN)


def test_02_stop_loss_wartet_nicht_auf_die_historie():
    """Der Bot haelt 2 Aktien, ein Mensch hat eine desselben Titels gekauft und nicht eingetragen. Der Kurs faellt unter den Stop, die Order-Historie
    antwortet nicht. Der Stop im Markt lag bis eben noch dort, die 2 des Bots sind also da: Er verkauft sie sofort und wartet nicht drei Minuten"""
    b, e, _ = beide([], [])
    e.watchlist_getter = lambda: [{"yf_symbol": "AAA", "t212_ticker": AAA, "name": "AAA", "market": "US"}]
    mensch(b, 1.0)
    minuten(e, 2)
    b.titel[AAA]["kurs"] = 94.9
    b.stoere("GET", "/history/orders", 500, mal=999)
    minuten(e, 1)
    assert verkauft(b) == [2.0] and b.menge(AAA) == 1.0, (verkauft(b), b.depot, MELDUNGEN)


def test_03_stop_fuer_den_rest_neben_eigenen():
    """Der Stop im Markt verkauft nur 1,2 von 2,2 Stueck, den Rest der Order verwirft Trading 212. Daneben liegen 1,1 eigene des Menschen. Sobald die
    Historie das zeigt, stimmt das Journal wieder, und der Rest bekommt im selben Durchlauf einen neuen Stop, nicht erst eine Minute spaeter"""
    b, e = position(2.2, 1.1)
    UHR.vor(minutes=15)
    minuten(e, 1)
    b.historie_nach_s = 90.0
    b._fuehre_aus(b.stops(AAA)[0], 94.72, 1.2 / 2.2)
    for _ in range(5):
        e._tick(S)
        if trade(e, AAA)["quantity"] < 2.2:
            break
        UHR.vor(minutes=1)
    assert nah(trade(e, AAA)["quantity"], 1.0) and [o["quantity"] for o in b.stops(AAA)] == [-1.0], (trade(e, AAA)["quantity"], b.stops(AAA))


if __name__ == "__main__":
    alle(globals(), "noch mehr Ablaeufe im Swing-Teil")
