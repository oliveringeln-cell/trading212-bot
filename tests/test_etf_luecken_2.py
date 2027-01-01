"""Noch mehr Ablaeufe fuer den ETF-Modus (app/etf_modus.py).

Fortsetzung von test_etf_luecken.py. Hier stehen die Ablaeufe, in denen sich eingebaute Fehler zeigen, die vorher als folgenlos galten
(gemeinsam/wissen/mutationstests.md). Broker, Uhr und Kurse kommen von dort.
Kein Netzwerk, kein Konto, kein echter API-Aufruf.
Start:  python tests/test_etf_luecken_2.py   (aus dem Projektordner)"""
import contextlib, json, pathlib, sys
from datetime import datetime, timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from test_etf_modus import BERLIN
from test_etf_luecken import (MELDUNGEN, TK, Absturz, Boerse, Journal, Uhr, Welt, aufstocken, bot_haengt, depot_nennt, druecken, em, ersetzt, faellt_aus, halten, meldung,
                              mensch, mit_eigenen, nach_der_naechsten_order, nicht_erreichbar, stirbt, vergessen, vom_bot)
from app.trading212_client import Trading212ApiError


# ================================================================ Ein Rest vom Runden
def test_01_rest_vom_runden_neben_eigenen():
    """Der Bot haelt laut Journal 2,203 Stueck, im Depot liegen 2,2 und dazu 1,1 des Menschen, zusammen 3,3. Fuer den Rechner ist 3,3 minus 1,1 nicht
    genau 2,2. Verkauft der Bot alles, sind die 0,003 Stueck trotzdem aus dem Journal. Sonst staende dort ein Rest, den es im Depot nicht gibt: Der Bot
    fragte den Menschen danach und kaufte bis zur Antwort nichts mehr"""
    assert 3.3 - 1.1 != 2.2
    w = Welt(440.6); w.b.erlaubt = w.b.gelernt = 3; Boerse.lage = "hoch"; w.tick()
    assert w.orders == [2.203], w.orders
    w.b.pos[TK] = (3.3, 100.0); w.eigene(1.1); Boerse.lage = "tief"; w.am("2027-01-13 10:00", 14)
    assert w.orders == [2.203, -2.2] and not w.lose and not w.sperre.exists(), (w.orders, w.journal, MELDUNGEN)
    print("OK 01: ein Rest vom Runden bleibt nicht im Journal stehen")


def test_02_ein_euro_und_das_depot_kommt_leer_an():
    """Der Bot haelt nur 0,01 Stueck fuer genau einen Euro. Einmal kommt das Depot leer an. Das ist kein Aktiensplit: Im Journal bleibt die 0,01
    stehen. Mit 0 Stueck im Journal scheiterte sonst jeder weitere Durchlauf an einer Teilung durch null"""
    w = Welt(2.0, swing_min_order_value=0.0); Boerse.lage = "hoch"; w.tick()
    assert w.orders == [0.01], w.orders
    w.b.stoerung = True; w.tick(); w.b.stoerung = False; w.tick(2)
    assert w.journal == 0.01 and not meldung("Aktiensplit"), (w.journal, MELDUNGEN)
    print("OK 02: ein Euro im ETF und ein leeres Depot -> kein Aktiensplit")


# ================================================================ Vergessene Verkaeufe
def test_03_vergessener_verkauf_und_zwei_neustarts():
    """Der Bot hat seinen Notverkauf vergessen, die Order wartet noch. Nach dem Neustart findet er sie. In derselben Minute wird sie ausgefuehrt, und das
    Programm startet noch einmal neu. Depot und Historie zeigen den Verkauf erst nach 100 Sekunden. Dass es die Order gibt, steht da schon in der
    Zustandsdatei: Der Bot wartet und verkauft nicht noch einmal 5, das waeren die des Menschen"""
    w = mit_eigenen(halten()); w.b.pos[TK] = (12.0, 100.0); w.eigene(7.0); vergessen(w, "wartet"); Boerse.lage = "tief"; w.tick()
    w.b.depot_nach = w.b.historie_nach = 100.0
    w.b.ausfuehren(); w.neustart(); w.tick(6)
    assert w.b.nr == 2 and vom_bot(w) == 0.0 and w.broker == 7.0 and not w.lose, (w.orders, w.journal)
    print("OK 03: ein wiedergefundener Verkauf wird sofort gemerkt")


# ================================================================ Kill-Switch
def test_04_kill_waehrend_der_bot_auf_antwort_wartet():
    """Der Mensch hat die 5 Stueck des Bots verkauft, seine eigenen (4 oder nur 0,8) liegen noch da. Der Bot hat danach gefragt und noch keine Antwort.
    Inzwischen hat der Mensch 5 fuer sich gekauft und nicht eingetragen. Beim Kill-Switch kommt das Depot fuenf Sekunden lang leer an. Damals lag vom Bot
    nichts mehr da: Er verkauft nichts, sieht nach fuenf Sekunden nur noch einmal nach (_was_bleibt) und sagt, was fehlt. Wartete er mit dem Verkaufen auf
    das Depot, hielte er die neuen 5 des Menschen fuer seine und verkaufte sie"""
    for eigene in (4.0, 0.8):
        w = halten(); w.b.pos[TK] = (5.0 + eigene, 100.0); w.eigene(eigene); mensch(w, -5.0); w.tick(12)
        assert w.zustand["frage"] == TK and w.zustand["frage_depot"] == eigene, w.zustand
        mensch(w, 5.0)
        depot, bis = w.b.get_portfolio, Uhr.jetzt + timedelta(seconds=5)
        w.b.get_portfolio = lambda: depot() if Uhr.jetzt >= bis else []
        zu, fehler, dauer = druecken(w)
        assert w.b.nr == 1 and w.broker == 5.0 + eigene and not zu and dauer <= 5 and "5 Stück sind NICHT verkauft" in str(fehler), (
            eigene, w.orders, zu, fehler, dauer)
    print("OK 04: Kill-Switch bei offener Frage -> neue Stuecke des Menschen bleiben")


def test_05_kill_waehrend_der_ersten_suche():
    """Gleich nach dem Start sucht der Bot nach vergessenen Verkaeufen. Genau dabei drueckt jemand den Kill-Switch. Der Durchlauf hoert auf, ohne zu
    stolpern und ohne selbst zu verkaufen: Das macht der Kill-Switch"""
    w = halten("tief"); w.neustart(); historie = w.b.get_order_history

    def gedrueckt(*a, **k):
        w.e._stop_event.set()
        return historie(*a, **k)
    w.b.get_order_history = gedrueckt
    w.tick()
    assert w.b.nr == 1 and w.journal == 5.0, w.orders
    print("OK 05: Kill-Switch waehrend der ersten Suche -> der Durchlauf hoert einfach auf")


@contextlib.contextmanager
def stirbt_nach(name):
    """Das Programm stirbt gleich nach diesem Eintrag ins Journal."""
    def eintragen(self, *a, **k):
        echt(self, *a, **k)
        raise Absturz()
    with ersetzt(Journal, name, eintragen) as echt:
        yield


def test_06_kill_nach_einem_absturz_beim_eintragen():
    """Der Kauf steht im Journal, da stirbt das Programm: In der Zustandsdatei gilt er noch als offen. Nach dem Neustart drueckt jemand den Kill-Switch,
    Trading 212 antwortet nicht, und der Verkauf geht unterwegs verloren. Zwanzig Minuten spaeter drueckt er noch einmal, jetzt kommt das Depot leer an.
    Der Verkauf ist nirgends zu finden, also geht er noch einmal raus. Dafuer muss der Bot wissen, dass der Kauf damals schon im Journal stand. Sonst
    hielte er die 5 Stueck fuer fremde und liesse sie liegen"""
    w = Welt(); Boerse.lage = "hoch"
    with stirbt_nach("log_entry"):
        stirbt(w)
    w.neustart()
    assert w.journal == 5.0 and w.zustand["absicht"], w.zustand
    w.b.historie_weg, w.b.get_portfolio, w.b.plan = True, nicht_erreichbar, ["unklar_weg"]
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0] and w.b.nr == 2 and not zu, (w.orders, zu, fehler)
    w.b.historie_weg, w.b.get_portfolio = False, lambda: []
    Uhr.weiter(1200); zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -5.0] and zu == [TK] and not w.lose, (w.orders, w.b.nr, zu, fehler)
    print("OK 06: Kill-Switch nach einem Absturz beim Eintragen -> der verlorene Verkauf geht noch einmal raus")


def test_07_frage_offen_und_der_mensch_hat_mehr_eingetragen_als_da_ist():
    """Der Mensch hat 4 eigene eingetragen und verkauft dann 6 Stueck: die 5 des Bots und eine eigene. Im Depot liegen noch 3. Sicher dem Bot gehoert
    davon nichts mehr, das Dashboard zeigt also 0 % und keinen negativen Anteil"""
    w = mit_eigenen(halten()); mensch(w, -6.0); gezeigt = []
    for _ in range(14):
        w.tick(); gezeigt.append(w.anzeige()["reason"])
    assert w.zustand["frage"] == TK and any("heute 0%" in x for x in gezeigt) and not any("heute -" in x for x in gezeigt), gezeigt
    print("OK 07: weniger da als eingetragen -> die Anzeige wird nicht negativ")


def test_08_kill_kauf_gebucht_und_der_verkauf_wartet_noch():
    """Der Bot haelt ein Stueck, der Mensch 2. Eben hat der Bot noch eins gekauft, das zeigen weder Depot noch Historie. Der Kill-Switch verkauft das erste,
    die Order wartet. Jetzt steht der Kauf in der Historie und wird gebucht. Das Depot von eben ist damit zu alt: Dort fehlt das neue Stueck, und das
    saehe aus, als waere der Verkauf schon durch. Der Bot fragt es neu ab und sagt am Ende, dass der Verkauf noch wartet"""
    w = Welt(400.0, etf_einsatz_pct=25.0); Boerse.lage = "hoch"; w.tick()
    w.b.pos[TK] = (3.0, 100.0); w.eigene(2.0); w.s["etf_einsatz_pct"] = 50.0; Uhr.stelle("2027-01-13 10:00")
    echt, altes_depot, alt_bis = w.b.get_portfolio, w.b.get_portfolio(), [Uhr.jetzt + timedelta(days=1)]
    w.b.get_portfolio = lambda: altes_depot if Uhr.jetzt < alt_bis[0] else echt()
    w.b.historie_weg = True; w.tick()
    assert w.orders == [1.0, 1.0] and w.journal == 1.0 and w.zustand["absicht"], (w.orders, w.zustand)

    def nach_dem_verkauf():
        w.b.historie_weg, liste, alt_bis[0] = False, w.b.get_open_orders, Uhr.jetzt + timedelta(seconds=1)

        def einmal():
            w.b.get_open_orders = nicht_erreichbar
            return liste()
        w.b.get_open_orders = einmal
    w.b.plan = ["wartet"]; nach_der_naechsten_order(w, nach_dem_verkauf)
    zu, fehler, _ = druecken(w)
    assert w.orders == [1.0, 1.0, -1.0] and len(w.b.offen) == 1, (w.orders, w.b.offen)
    assert not zu and "Verkauf von 1 Stück ist schon unterwegs" in str(fehler) and w.journal > 0, (zu, fehler, w.journal)
    print("OK 08: Kill-Switch, ein Verkauf wartet noch -> er gilt nicht als erledigt")


# ================================================================ Grenzen
def test_09_genau_der_mindestbetrag():
    """Die kleinste Order steht auf 500 Euro, und genau so viel will der Bot kaufen: Die Order geht raus"""
    w = Welt(swing_min_order_value=500.0); Boerse.lage = "hoch"; w.tick()
    assert w.orders == [5.0] and not meldung("Order zu klein"), (w.orders, MELDUNGEN)
    print("OK 09: eine Order ueber genau den Mindestbetrag geht raus")


def test_10_ab_17_uhr_zaehlt_der_naechste_handelstag():
    """Eine Order von 17:00 schafft es vielleicht nicht mehr vor Boersenschluss, sie wird spaetestens am naechsten Handelstag ausgefuehrt. So lange muss
    der Bot auf sie warten. Eine von 16:59 gilt noch fuer denselben Tag, eine vom Freitag um 17:00 bis Montag"""
    for tag, uhrzeit, soll in (("2027-01-12", "16:59", "2027-01-12"), ("2027-01-12", "17:00", "2027-01-13"), ("2027-01-15", "17:00", "2027-01-18")):
        wann = datetime.strptime(f"{tag} {uhrzeit}", "%Y-%m-%d %H:%M").replace(tzinfo=BERLIN).timestamp()
        assert em.EtfModus._handelstag_ab(wann).isoformat() == soll, (tag, uhrzeit)
    print("OK 10: ab 17 Uhr gilt eine Order fuer den naechsten Handelstag")


# ================================================================ Zustandsdatei
# ================================================================ Kill-Switch
def test_11_kill_und_der_etf_modus_stuerzt_ab():
    """Kill-Switch, und im Notverkauf des ETF-Modus steckt ein Programmfehler. Dann verkauft der Bot die Anteile wie jede andere Position. Sonst blieben sie ohne
    Meldung liegen, und nach dem Kill-Switch laeuft kein Durchlauf mehr, der es nachholt"""
    for alles in (False, True):
        w = halten()
        with ersetzt(em.EtfModus, "not_aus", nicht_erreichbar), ersetzt(em.EtfModus, "unterwegs", nicht_erreichbar):
            antwort = w.e.kill(liquidate_all=alles)
        assert w.orders == [5.0, -5.0] and not w.broker and not w.journal and antwort == {"closed_positions": [TK], "errors": []}, (alles, w.orders, antwort)
    print("OK 11: Kill-Switch, der ETF-Modus stuerzt ab -> die Anteile werden trotzdem verkauft")


def test_12_alles_verkaufen_und_ein_verkauf_wartet_noch():
    """„Alles verkaufen“, und das Journal ist nicht lesbar. Der Verkauf der 5 Anteile des Bots wartet beim Broker, im Depot liegen sie noch, dazu 2 des Menschen.
    Fuer die 5 geht keine zweite Order raus, nur eine fuer die 2. Gehoert der Ordner data/ dagegen zu einem anderen Konto, zaehlt die wartende Order darin
    nicht: Dann geht alles raus, was in diesem Konto liegt"""
    w = halten(); w.b.pos[TK] = (7.0, 100.0); w.b.plan = ["wartet"]
    with ersetzt(Journal, "get_all_open_trades", nicht_erreichbar):
        antwort = w.e.kill(liquidate_all=True)
    assert w.orders == [5.0, -2.0] and [z["order"]["quantity"] for z in w.b.offen] == [-5.0], (w.orders, w.b.offen, antwort)
    w.b.offen.clear(); w.e._konto_passt = lambda **k: False
    antwort = w.e.kill(liquidate_all=True)
    assert w.orders == [5.0, -2.0, -5.0] and not w.broker, (w.orders, antwort)
    print("OK 12: Alles verkaufen, ein Verkauf wartet noch -> keine zweite Order fuer dieselben Anteile")



# ================================================================ Die Antwort kommt, waehrend Trading 212 ausfaellt
def gefragt():
    """Der Bot haelt 5 Stueck. Ein Mensch hat 2 davon verkauft, und die Order-Historie zeigt das nicht. Der Bot hat gefragt, dann faellt Trading 212 aus.
    Rueckgabe: die Welt, und eine Funktion, die sie so viele Minuten ausfallen laesst."""
    w = halten(); w.b.hand_sichtbar = False; mensch(w, -2.0); w.tick(12)
    assert w.zustand["frage"] == TK and w.zustand["frage_depot"] == 3.0 and w.sperre.exists(), w.zustand

    def ausfall(minuten):
        with ersetzt(w.b, "get_account_cash", nicht_erreichbar):
            for _ in range(minuten):
                try:
                    w.tick()
                except Trading212ApiError:
                    Uhr.weiter(60)
                else:
                    raise AssertionError("der Durchlauf haette scheitern muessen")
    return w, ausfall


def test_13_antwort_waehrend_eines_ausfalls_und_danach_noch_gehandelt():
    """Der Mensch antwortet waehrend des Ausfalls: 3 Stueck im Depot stimmen. Danach kauft er 1 fuer sich, traegt es ein und verkauft es wieder, ohne die Datei zu
    berichtigen. Seine Antwort galt fuer keine eigenen, in der Datei steht jetzt aber 1. Der Bot fragt also neu. Hielte er die 1 fuer einen Teil der Antwort,
    truege er 3 statt 2 Stueck aus und kaufte ein Stueck zu viel nach"""
    w, ausfall = gefragt()
    ausfall(2); w.sperre.unlink(); ausfall(2)
    mensch(w, 1.0); w.eigene(1.0); ausfall(3); mensch(w, -1.0); ausfall(2)
    w.tick(6)
    assert w.journal == 5.0 and w.sperre.exists() and w.zustand["frage"] == TK and w.orders[:1] == [5.0] and vom_bot(w) == 5.0, (w.journal, w.orders, MELDUNGEN)
    assert meldung("Davon sind laut eigene_bestaende.json 1 deine"), MELDUNGEN
    w.eigene(0.0); w.sperre.unlink(); w.tick(4)
    assert w.verkauft() == [(2.0, 100.0)] and not w.sperre.exists(), (w.verkauft(), MELDUNGEN)
    print("OK 13: Antwort waehrend eines Ausfalls, danach noch gehandelt -> der Bot fragt neu")


def test_14_antwort_waehrend_eines_ausfalls():
    """Der Mensch antwortet waehrend des Ausfalls und handelt danach nicht mehr. Sobald Trading 212 wieder da ist, uebernimmt der Bot die 3 Stueck nach drei
    Durchlaeufen, ohne noch einmal zu fragen. Auch wenn er dazwischen neu gestartet ist, und auch neben eingetragenen Stuecken des Menschen"""
    for neustart, eigene in ((False, 0.0), (True, 0.0), (False, 4.0)):
        w, ausfall = gefragt()
        if eigene:
            w.b.pos[TK] = (3.0 + eigene, 100.0); w.eigene(eigene); w.tick(12)
            assert w.zustand["frage_depot"] == 7.0 and w.sperre.exists(), w.zustand
        ausfall(1); w.sperre.unlink(); ausfall(3)
        assert w.zustand["frage_eigene"] == eigene, w.zustand
        if neustart:
            w.neustart()
        w.tick(2)
        assert w.journal == 5.0 and not w.verkauft(), (neustart, w.journal)
        w.tick()
        assert w.verkauft() == [(2.0, 100.0)] and not w.sperre.exists() and meldung(f"{TK} angepasst"), (neustart, eigene, w.verkauft(), MELDUNGEN)
    print("OK 14: Antwort waehrend eines Ausfalls -> danach gilt sie, ohne neue Frage")


def test_15_noch_keine_antwort():
    """Solange die Sperrdatei da ist, hat niemand geantwortet: Der Bot merkt sich nichts und traegt nichts aus, auch nicht nach einem Ausfall. Ist gar nichts gefragt,
    schreibt er seine Zustandsdatei deshalb nicht jede Minute neu"""
    w, ausfall = gefragt()
    ausfall(3); w.tick(6)
    assert w.zustand["frage_eigene"] is None and w.journal == 5.0 and w.sperre.exists() and not w.verkauft(), w.zustand
    w = halten(); w.tick(2)
    geschrieben = []
    with ersetzt(em.EtfModus, "_speichern", lambda self, pflicht=True: geschrieben.append(pflicht)):
        w.e._etf_modus().freigabe_merken(w.s)
    assert not geschrieben, geschrieben
    print("OK 15: ohne Antwort merkt sich der Bot auch keine")


# ================================================================ Aktiensplit 3 zu 2
def test_16_aktiensplit_drei_zu_zwei_und_kleiner_kauf():
    """Aus 0,55 Stueck werden bei 3 zu 2 genau 0,825. Der Rechner macht daraus den Faktor 1,4999999999999998, trotzdem ist es ein Split. Kauft dagegen ein Mensch ein
    Fuenftel dazu, ist es keiner, auch wenn der Betrag zufaellig passt: Nach Teilverkaeufen steht im Depot ein anderer Einstand als im Journal"""
    assert 0.825 / 0.55 < 1.5
    w = halten(bar=110.0)
    assert w.journal == 0.55
    w.b.pos[TK] = (0.825, 200.0 / 3); Boerse.kurs = 200.0 / 3; w.tick(3)
    assert w.journal == 0.825 and meldung("Aus 0.55 wurden 0.825 Stück") and w.orders == [0.55] and not w.sperre.exists(), (w.journal, w.orders, MELDUNGEN)
    w = halten(); w.b.pos[TK] = (6.0, 83.0); w.tick(4)
    assert w.journal == 5.0 and not meldung("Aktiensplit"), (w.journal, MELDUNGEN)
    print("OK 16: Split 3 zu 2 mit krummer Stueckzahl erkannt, ein kleiner Kauf von Hand ist keiner")


def test_17_alles_von_hand_verkauft_und_fuer_denselben_betrag_gekauft():
    """Der Kurs ist auf 160 gestiegen. Ein Mensch verkauft die 5 Stueck des Bots und kauft fuer 500 Euro, so viel wie der Bot damals, 3,125 eigene. Im Depot sieht das
    aus wie ein Split 5 zu 8. In der Order-Historie stehen aber ein Verkauf und ein Kauf: Der Bot traegt seine 5 aus und fragt, wem die 3,125 gehoeren. Sonst
    hielte er sie fuer seine und verkaufte sie beim naechsten Signal"""
    w = halten(); Boerse.kurs = 160.0; mensch(w, -5.0); mensch(w, 3.125)
    assert w.b.pos[TK] == (3.125, 160.0), w.b.pos
    w.tick(6)
    assert not meldung("Aktiensplit") and w.verkauft() == [(5.0, 160.0)] and w.journal == 0 and w.sperre.exists(), (w.journal, w.verkauft(), MELDUNGEN)
    w.sperre.unlink(); w.tick(12)
    assert meldung("Bei Trading 212 liegen 3.125 Stück") and w.orders == [5.0, -5.0, 3.125] and w.broker == 3.125, (w.orders, w.broker, MELDUNGEN)
    # Echte Splits, und in der Order-Historie steht noch etwas anderes: Der Mensch hat vor dem Kauf des Bots sein eigenes Stueck verkauft, seinen Kauf zeigt sie nicht
    # mehr. Oder der Bot hat nach dem Kauf schon einen Teil verkauft
    w = Welt(); mensch(w, 1.0); mensch(w, -1.0); w.b.historie = [z for z in w.b.historie if z["order"]["quantity"] < 0]
    assert len(w.b.historie) == 1 and not w.b.pos.get(TK), (w.b.historie, w.b.pos)
    Uhr.stelle("2027-01-12 11:00"); Boerse.lage = "hoch"; w.tick(); Uhr.stelle("2027-01-13 10:00")
    assert w.journal == 5.0, w.orders
    w.b.pos[TK] = (10.0, 50.0); Boerse.kurs = 50.0; w.tick(2)
    assert w.journal == 10.0 and meldung("Aus 5 wurden 10 Stück"), (w.journal, MELDUNGEN)
    w = halten("mitte"); w.tick()
    assert w.orders == [5.0, -3.33] and w.journal == 1.67, (w.orders, w.journal)
    w.b.pos[TK] = (3.34, 50.0); Boerse.kurs = 50.0; w.tick(2)
    assert w.journal == 3.34 and meldung("Aus 1.67 wurden 3.34 Stück"), (w.journal, MELDUNGEN)
    print("OK 17: alles von Hand verkauft und fuer denselben Betrag gekauft -> kein Split")


def test_18_der_aktiensplit_steht_selbst_in_der_historie():
    """Aus 5 Stueck zu 100 Euro werden 10 zu 50. Laut Doku stehen Aktiensplits mit in der Order-Historie, gemessen hat es noch niemand: vermutlich als Verkauf der alten 5
    und Kauf der neuen 10, oder nur mit den 5, die dazukamen. Der Bot erkennt den Split trotzdem. Verkauft danach ein Mensch 3 in der App, traegt er genau die aus"""
    for art, von, zeilen in (("STOCK_SPLIT", "SYSTEM", (-5.0, 10.0)), ("STOCK_SPLIT", None, (-5.0, 10.0)), ("STOCK_SPLIT", "SYSTEM", (5.0,)), ("TRADE", "SYSTEM", (-5.0, 10.0))):
        w = halten()
        for nr, menge in enumerate(zeilen):
            zeile = w.b._zeile(f"split{nr}", TK, menge, "FILLED", menge, 100.0 if menge < 0 else 50.0)
            zeile["fill"]["type"] = art
            zeile["order"].pop("initiatedFrom", None)
            zeile["order"].update({"initiatedFrom": von} if von else {})
            w.b.historie.append(zeile)
        w.b.pos[TK] = (10.0, 50.0); Boerse.kurs = 50.0; w.tick(3)
        assert w.journal == 10.0 and meldung("Aus 5 wurden 10 Stück") and not w.sperre.exists() and w.orders == [5.0], (art, von, zeilen, w.journal, w.orders, MELDUNGEN)
        if art != "TRADE":
            mensch(w, -3.0); w.tick(6)
            assert w.verkauft() == [(3.0, 50.0)] and w.journal == 7.0 and w.broker == 7.0, (art, von, zeilen, w.verkauft(), w.journal, MELDUNGEN)
    print("OK 18: ein Aktiensplit in der Order-Historie ist kein Handel")


def test_19_split_nachdem_der_mensch_seine_eigenen_verkauft_hat():
    """Ein Mensch hielt 4 eigene Stueck und hat sie nach dem Kauf des Bots verkauft und ausgetragen. Danach passten Journal und Depot wieder zusammen. Am naechsten
    Tag werden aus den 5 Stueck des Bots 10: Der Verkauf von gestern spricht nicht gegen einen Split. Nach einem Neustart weiss der Bot nicht mehr, dass gestern
    alles gestimmt hat. Dann fragt er lieber und kauft so lange nichts"""
    for neustart in (False, True):
        w = mit_eigenen(halten()); w.tick(2)
        mensch(w, -4.0); w.eigene(0.0); w.tick(3)
        w.am("2027-01-13 12:00", 2)
        assert w.journal == w.broker == 5.0 and not w.sperre.exists() and w.orders == [5.0, -4.0], (w.journal, w.broker, w.orders, MELDUNGEN)
        Uhr.stelle("2027-01-14 08:00"); MELDUNGEN.clear()
        w.b.pos[TK] = (10.0, 50.0); Boerse.kurs = 50.0
        if neustart:
            w.neustart()
        w.tick(5)
        if neustart:
            assert w.journal == 5.0 and meldung("Bei Trading 212 liegen 10 Stück") and w.sperre.exists(), (w.journal, w.sperre.exists(), MELDUNGEN)
        else:
            assert w.journal == 10.0 and meldung("Aus 5 wurden 10 Stück") and not w.sperre.exists(), (w.journal, w.sperre.exists(), MELDUNGEN)
        assert w.orders == [5.0, -4.0], w.orders
    print("OK 19: ein alter Verkauf eines Menschen verdeckt keinen Aktiensplit")


def test_20_das_depot_hinkt_nach_und_es_sieht_aus_wie_ein_split():
    """Wie 17, aber das Depot zeigt Handel erst 90 Sekunden spaeter. In dieser Zeit passt es noch zum Journal, obwohl der Mensch die 5 Stueck des Bots schon verkauft und
    3,125 eigene gekauft hat. Der Bot sieht deshalb auch nach, was kurz davor gehandelt wurde, und haelt die 3,125 nicht fuer seine"""
    w = halten(); w.tick(3)
    w.b.depot_nach = 90.0
    Boerse.kurs = 160.0; mensch(w, -5.0); mensch(w, 3.125); Uhr.weiter(5)
    w.tick(8)
    assert not meldung("Aktiensplit") and w.verkauft() == [(5.0, 160.0)] and w.journal == 0 and w.sperre.exists(), (w.journal, w.verkauft(), MELDUNGEN)
    print("OK 20: das Depot hinkt nach -> kein Split")


def test_21_kill_und_danach_liegt_noch_etwas_da():
    """Gleich nach einem Aktiensplit, bevor der Bot ihn bemerkt, drueckt jemand den Kill-Switch. Im Journal stehen 5 Stueck, im Depot liegen 10. Verkauft
    werden 5, und der Bot sagt, dass noch 5 da sind. Dasselbe, wenn ein Mensch 2 gekauft und nicht eingetragen hat. Hat er sie eingetragen, sagt er nichts und
    wartet auch nicht"""
    satz = "liegen noch {:g} Stück, von denen der Bot nichts weiß"
    w = halten(); w.b.pos[TK] = (10.0, 50.0); Boerse.kurs = 50.0
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -5.0] and zu == [TK] and w.broker == 5.0 and len(fehler) == 1 and satz.format(5) in fehler[0], (w.orders, zu, fehler)
    assert satz.format(5) in str(MELDUNGEN), MELDUNGEN
    for nachher in ("geht", "geht nicht", "zeigt den Verkauf noch nicht"):
        w = halten(); w.b.pos[TK] = (7.0, 100.0)
        if nachher == "geht nicht":
            nach_der_naechsten_order(w, lambda: setattr(w.b, "get_portfolio", lambda: [] if w.lose else nicht_erreichbar()))
        if nachher == "zeigt den Verkauf noch nicht":
            w.b.depot_nach = 60.0
        zu, fehler, _ = druecken(w)
        assert w.orders == [5.0, -5.0] and zu == [TK] and w.broker == 2.0 and len(fehler) == 1 and satz.format(2) in fehler[0], (nachher, w.orders, zu, fehler)
    for mehr, erwartet in ((0.009, 0), (0.02, 1)):                                                   # 90 Cent sind nicht der Rede wert, 2 Euro schon
        w = halten(); w.b.pos[TK] = (5.0 + mehr, 100.0); depot_nennt(w, current_price=0.0)           # das Depot nennt gerade keinen Kurs
        zu, fehler, _ = druecken(w)
        assert zu == [TK] and len(fehler) == erwartet and all(satz.format(mehr) in f for f in fehler), (mehr, zu, fehler)
    w = mit_eigenen(halten()); w.b.pos["AAPL_US_EQ"] = (3.0, 200.0)                                  # andere Titel gehen den ETF-Modus nichts an
    zu, fehler, dauer = druecken(w)
    assert (zu, fehler) == ([TK], []) and w.broker == 4.0 and dauer < 5, (w.orders, zu, fehler, dauer)
    w = halten(); w.b.pos[TK] = (7.0, 100.0); antwort = w.e.kill(liquidate_all=True)                 # „alles verkaufen“ nimmt auch die 2 mit
    assert w.orders == [5.0, -5.0, -2.0] and antwort == {"closed_positions": [TK, f"{TK} (extern/manuell gehalten)"], "errors": []}, (w.orders, antwort)
    print("OK 21: Kill-Switch, danach liegt noch etwas da, das der Bot nicht kennt -> er sagt es")


def test_22_kill_und_die_unbekannten_stuecke_sind_schon_erklaert():
    """Der letzte Kauf des Bots ist nirgends zu finden, im Depot liegen aber 2 Stueck mehr, als er kennt. Der Kill-Switch sagt, dass der Kauf ungeklaert ist und
    dass man nachsehen soll, das genuegt. Haengt der Bot-Thread noch in einer Anfrage, sagt er dazu auch nichts: Was da liegt, hat vielleicht gerade der Bot
    gekauft. Er drueckt danach selbst noch einmal, und dann steht es im Bericht"""
    w = aufstocken(); w.b.plan = ["unklar_weg"]; w.tick(); w.b.pos[TK] = (3.66, 100.0)
    zu, fehler, _ = druecken(w)
    assert w.orders == [1.66, -1.66] and len(fehler) == 1 and "Der letzte Kauf (3.34 Stück) ist noch ungeklärt" in fehler[0], (w.orders, zu, fehler)
    w = halten(); w.b.pos[TK] = (7.0, 100.0)
    with bot_haengt(w):
        zu, fehler, dauer = druecken(w)
    assert w.orders == [5.0, -5.0] and "nichts weiß" not in str(fehler) and dauer < 5, (w.orders, fehler, dauer)
    print("OK 22: Kill-Switch, die Stuecke sind schon erklaert -> kein zweiter Satz dazu")


def test_23_kill_und_das_depot_ist_nicht_auf_dem_neuesten_stand():
    """Der Bot hat eben 3,33 seiner 5 Stueck verkauft, das Depot zeigt das erst zwei Sekunden spaeter. Der Kill-Switch verkauft den Rest und haelt die 3,33 nicht fuer
    unbekannte Stuecke. Liegen dazu 2 eines Menschen da, nennt er genau die. Kommt das Depot beim Druck gar nicht an und wird sein Verkauf nur halb ausgefuehrt,
    sieht er beim zweiten Verkauf nach"""
    for mensch_hat in (0.0, 2.0):
        w = halten("mitte"); w.tick(); w.b.pos[TK] = (1.67 + mensch_hat, 100.0)
        w.b.alt.append((Uhr.jetzt.timestamp() + 2, {TK: (5.0 + mensch_hat, 100.0)}))
        assert w.orders == [5.0, -3.33] and w.b.get_portfolio()[0].quantity == 5.0 + mensch_hat
        zu, fehler, _ = druecken(w)
        assert w.orders == [5.0, -3.33, -1.67] and zu == [TK] and round(w.broker, 6) == mensch_hat, (w.orders, zu, fehler)
        assert len(fehler) == 1 and "liegen noch 2 Stück, von denen der Bot nichts weiß" in fehler[0] if mensch_hat else not fehler, (mensch_hat, fehler)
    w = halten(); w.b.pos[TK] = (7.0, 100.0); w.b.plan = ["teil"]; faellt_aus(w.b, "get_portfolio")
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -2.5, -2.5] and zu == [TK] and len(fehler) == 1 and "liegen noch 2 Stück, von denen der Bot nichts weiß" in fehler[0], (w.orders, zu, fehler)
    print("OK 23: Kill-Switch, das Depot hinkt nach oder fehlt -> die Zahl stimmt trotzdem")


if __name__ == "__main__":
    for name, test in sorted((n, t) for n, t in globals().items() if n.startswith("test_")):
        test()
    print("ALLE TESTS BESTANDEN")
