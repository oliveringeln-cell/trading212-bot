"""Tests: Stellen im ETF-Modus, an denen direkt Geld hängt und an denen bisher kein Test einen Fehler bemerkt hätte.

Fortsetzung von test_etf_luecken_2.py. Ein Werkzeug hat 12.445 kleine Fehler in den Bot eingebaut (gemeinsam/wissen/mutationstests.md). Die Abläufe
hier gehören zu denen, die an einer Stelle mit Geld saßen und keinem Test auffielen. Die für den Swing-Modus stehen in test_bot_luecken_4.py. Der
letzte Satz jedes Tests sagt, was sonst passiert. Broker, Uhr und Kurse kommen aus test_etf_luecken.py. Kein Netz, kein Konto.
Start:  python tests/test_etf_luecken_3.py             alle Tests
        python tests/test_etf_luecken_3.py test_03     nur Tests, deren Name so beginnt"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from test_etf_luecken import (ETF, ETF2, MELDUNGEN, TK, TK2, Boerse, Uhr, Welt, Zwei, aufstocken, druecken, em, ersetzt, gefragt, halten, liste_zeigt,
                              meldung, mensch, nicht_erreichbar, vom_bot, zwei_etfs)
from app.trading212_client import Trading212Client


# ================================================================ Kill-Switch
def test_01_kill_im_trockenlauf():
    """Trockenlauf: Der Bot hat 5 Stück nur auf dem Papier gekauft. Im Depot liegen trotzdem 5, die gehören einem Menschen. Der Kill-Switch trägt die
    5 auf dem Papier aus und sendet nichts. Sonst verkaufte er die echten Stücke des Menschen."""
    w = Welt(dry_run=True)
    Boerse.lage = "hoch"
    w.tick()
    assert w.journal == 5.0 and not w.b.orders
    w.b.pos[TK] = (5.0, 100.0)
    zu, fehler, _ = druecken(w)
    assert not w.b.orders and w.broker == 5.0 and w.journal == 0 and zu == [TK] and not fehler, (w.b.orders, w.journal, zu, fehler)
    print("OK 01: Kill-Switch im Trockenlauf -> es geht keine echte Order raus")


def test_02_kill_nach_einem_verkauf_ueber_genauso_viele():
    """Der Bot hat von 5 Stück 3,33 verkauft und am nächsten Tag 1,66 nachgekauft, jetzt hält er wieder 3,33. Im Journal fehlt die Nummer des
    Verkaufs, weil die Antwort verloren ging. Jemand drückt den Kill-Switch, und im Notverkauf des ETF-Modus steckt ein Programmfehler: Die Engine
    verkauft selbst. Sie weiß, dass der Verkauf von gestern älter ist als der letzte Kauf. Sonst hielte sie ihn für den Notverkauf, und alles bliebe
    liegen, obwohl im Bericht „geschlossen“ steht."""
    w = halten("mitte")
    w.b.historie_nach = 3600.0
    w.b.plan = ["unklar_da"]
    w.tick(8)
    assert w.orders == [5.0, -3.33] and w.verkauft() == [(3.33, 100.0)], (w.orders, w.verkauft())
    w.s["etf_einsatz_pct"] = 100.0
    w.am("2027-01-14 10:00")
    assert w.orders == [5.0, -3.33, 1.66] and w.journal == 3.33, (w.orders, w.journal)
    with ersetzt(em.EtfModus, "not_aus", nicht_erreichbar):
        zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -3.33, 1.66, -3.33] and not w.broker and not w.journal and zu == [TK] and not fehler, (w.orders, w.journal, zu, fehler)
    print("OK 02: Kill-Switch, ein alter Verkauf über genauso viele Stücke zählt nicht")


def test_03_kill_und_trading_212_fuehrt_nur_einen_teil_aus():
    """Wieder stürzt der Notverkauf des ETF-Modus ab, und die Engine verkauft. Der Bot hat in zwei Schritten gekauft, 1,66 und 3,34 Stück. Trading 212
    führt von ihrer Order über 5 nur die Hälfte aus: Im Journal bleiben 2,5 stehen. Wartet die Order erst, und die Hälfte kommt später, verkauft der
    zweite Druck die übrigen 2,5, und im Journal steht nichts mehr. Sonst wäre es leer, obwohl noch 2,5 da sind, oder es stünden 2,5 darin, obwohl
    alles weg ist."""
    w = aufstocken()
    w.tick()
    w.b.plan = ["teil"]
    with ersetzt(em.EtfModus, "not_aus", nicht_erreichbar):
        zu, fehler, _ = druecken(w)
    assert w.orders == [1.66, 3.34, -2.5] and w.journal == w.broker == 2.5 and not zu and "nur 2.5 von 5" in str(fehler), (w.orders, zu, fehler)

    w = aufstocken()
    w.tick()
    w.b.plan = ["wartet"]
    with ersetzt(em.EtfModus, "not_aus", nicht_erreichbar):
        druecken(w)
        assert w.journal == 5.0 and len(w.b.offen) == 1, (w.journal, w.b.offen)
        nr = w.b.offen.pop()["order"]["id"]
        w.b._fuelle(nr, TK, -2.5, bestellt=-5.0)
        zu, fehler, _ = druecken(w)
    assert w.orders == [1.66, 3.34, -2.5, -2.5] and not w.broker and not w.journal and zu == [TK], (w.orders, w.journal, zu, fehler)
    print("OK 03: Kill-Switch, nur ein Teil ausgeführt -> im Journal steht, was noch da ist")


def test_04_kill_bei_offener_frage_und_das_depot_kam_einmal_leer_an():
    """Dem Bot fehlen 2 von 5 Stück, daneben liegen 4 eines Menschen. Der Bot hat gefragt, und der Mensch hat seine Datei danach noch einmal
    gespeichert. Jetzt kommt das Depot einmal leer an, und jemand drückt den Kill-Switch. Einmal leer ist nur ein Aussetzer: Der Bot verkauft die 3,
    die sicher ihm gehören. Sonst glaubte er, es sei alles weg, und ließe sie liegen."""
    w = gefragt(halten())
    w.eigene(4.0)
    w.b.stoerung = True
    w.tick()
    zu, fehler, _ = druecken(w)
    assert vom_bot(w) == 2.0 and w.broker == 4.0 and "2 Stück sind NICHT verkauft" in str(fehler), (w.orders, zu, fehler)
    print("OK 04: Kill-Switch, das Depot kam einmal leer an -> was sicher dem Bot gehört, geht raus")


def test_05_kill_bei_offener_frage_und_ein_verkauf_laeuft_noch():
    """Dem Bot fehlen 2 von 5 Stück, daneben liegen 4 eines Menschen. Er hat gefragt und verkauft erst einmal die 3, die sicher ihm gehören. Die Order
    wartet noch, da drückt jemand den Kill-Switch, und das Depot kommt leer an. Der Bot sendet nichts Zweites. Sonst verkaufte er 2 mehr, und die
    gehören vielleicht dem Menschen."""
    w = halten("tief")
    w.b.plan = ["wartet"]
    gefragt(w)
    w.tick(3)
    assert [z["order"]["quantity"] for z in w.b.offen] == [-3.0], w.b.offen
    w.b.stoerung = True
    zu, fehler, _ = druecken(w)
    assert len(w.b.offen) == 1 and w.b.nr == 2 and "Verkauf von 3 Stück ist schon unterwegs" in str(fehler), (w.orders, w.b.offen, fehler)
    w.b.ausfuehren()
    assert w.broker == 4.0, w.broker
    print("OK 05: Kill-Switch neben einem laufenden Verkauf -> kein zweiter")


def test_06_kill_bei_offener_frage_und_der_mensch_hat_nachgekauft():
    """Ein Mensch hat 2 der 5 Stück des Bots verkauft, der Bot hat danach gefragt. Inzwischen hat der Mensch 2 für sich gekauft und nicht eingetragen.
    Jemand drückt den Kill-Switch, und das Depot kommt die ganze Zeit leer an. Der Bot verkauft die 3, die damals noch da waren, und danach nichts
    mehr. Sonst gingen gleich darauf auch die 2 des Menschen raus."""
    w = halten()
    w.b.hand_sichtbar = False
    mensch(w, -2.0)
    w.tick(12)
    assert w.zustand["frage"] == TK and w.zustand["frage_depot"] == 3.0, w.zustand
    mensch(w, 2.0)
    w.b.stoerung = True
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -2.0, 2.0, -3.0] and w.broker == 2.0 and "2 Stück sind NICHT verkauft" in str(fehler), (w.orders, zu, fehler)
    print("OK 06: Kill-Switch bei offener Frage -> neue Stücke des Menschen bleiben, auch wenn das Depot leer ankommt")


def test_07_zweiter_druck_und_der_mensch_hat_gekauft():
    """Der Notverkauf kam bei Trading 212 nie an, der Bot weiß das nicht. Danach kauft ein Mensch 2 Stück, und die Order-Historie zeigt das noch
    nicht. Nach elf Minuten drückt jemand noch einmal. Die alte Order ist nirgends zu finden, und im Depot liegt mehr statt weniger: Der Bot verkauft
    seine 5. Sonst wartete er auf die alte Order und verkaufte nichts."""
    w = halten()
    w.b.plan = ["unklar_weg"]
    druecken(w)
    assert w.orders == [5.0] and w.zustand["notverkauf"], w.zustand
    w.b.hand_sichtbar = False
    mensch(w, 2.0)
    Uhr.weiter(660)
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, 2.0, -5.0] and w.broker == 2.0 and not w.journal, (w.orders, zu, fehler)
    print("OK 07: zweiter Druck nach einem verlorenen Notverkauf -> er geht noch einmal raus")


def test_08_kill_storniert_den_kauf_und_die_liste_zeigt_ihn_noch():
    """Die Antwort auf einen Kauf ging verloren, und er wartet bei Trading 212. Jemand drückt den Kill-Switch, der storniert ihn. In der Liste der
    offenen Orders steht er danach noch, aber als storniert. Damit ist er erledigt, und es gibt nichts zu melden. Sonst bliebe er für den Bot offen:
    Im Bericht stünde, er sei ungeklärt, und die Kaufsperre bliebe."""
    w = Welt()
    w.b.plan = ["unklar_wartet"]
    w.tick()
    echt = w.b.cancel_order

    def storno(nr):
        zeile = next(z for z in w.b.offen if z["order"]["id"] == nr)
        echt(nr)
        zeile["order"]["status"] = "CANCELLED"
        w.b.offen.append(zeile)
    w.b.cancel_order = storno
    assert w.sperre.exists() and len(w.b.offen) == 1, w.zustand
    zu, fehler, _ = druecken(w)
    assert not fehler and not w.sperre.exists() and w.zustand["absicht"] is None, (zu, fehler, w.zustand)
    print("OK 08: Kill-Switch, ein stornierter Kauf steht noch in der Liste -> er ist erledigt")


def test_09_kill_und_der_mensch_verkauft_genauso_viele():
    """Ein Kauf über 1,66 Stück kam nie bei Trading 212 an, das weiß der Bot noch nicht. Ein Mensch hält selbst 1,66 und will sie verkaufen, seine
    Limit-Order wartet. Die Liste nennt weder Richtung noch Herkunft, nur die Menge mit Minuszeichen. Jemand drückt den Kill-Switch: Die Order des
    Menschen bleibt liegen. Sonst hielte der Bot sie für seinen Kauf und stornierte sie."""
    w = Welt()
    w.b.pos[TK] = (1.66, 100.0)
    w.eigene(1.66)
    w.b.offen.append(w.b._zeile("hand1", TK, -1.66, "NEW"))
    liste_zeigt(w, "side", "initiatedFrom", type="LIMIT")
    w.b.plan = ["unklar_weg"]
    w.tick()
    assert w.b.nr == 1 and w.zustand["absicht"]["unklar"], w.zustand
    zu, fehler, _ = druecken(w)
    assert [z["order"]["id"] for z in w.b.offen] == ["hand1"] and "Kauf (1.66 Stück) ist noch ungeklärt" in str(fehler), (w.b.offen, fehler)
    print("OK 09: Kill-Switch, die Verkaufs-Order eines Menschen bleibt liegen")


def test_10_kill_neben_zwei_verkaeufen_von_eben():
    """Der Bot will 2 seiner 5 Stück verkaufen, ausgeführt wird nur eins. Er trägt es aus und sendet das zweite noch einmal, das wartet jetzt. Da
    drückt jemand den Kill-Switch. Das Depot zeigt kurz wieder den Stand von vorhin, und der Notverkauf über die übrigen 3 kommt nie an. Danach wird
    das zweite Stück verkauft, und ein Mensch kauft ein halbes für sich. Nach elf Minuten drückt jemand noch einmal. Der Bot rechnet beide Verkäufe
    heraus: Von den 3 ist noch keins weg, also gehen sie jetzt raus. Sonst hielte er das Stück von vorhin für einen Teil des Notverkaufs, wartete auf
    den Rest und verkaufte nichts."""
    w = halten("mitte")
    w.s["etf_einsatz_pct"] = 90.0                                        # ein Drittel davon, das sind 3 Stück
    w.b.plan = ["teil", "wartet", "unklar_weg"]
    w.tick(3)
    assert w.verkauft() == [(1.0, 100.0)] and w.broker == 4.0, (w.verkauft(), w.broker)
    w.tick(1, abstand=5)
    assert [z["order"]["quantity"] for z in w.b.offen] == [-1.0], w.b.offen
    w.b.alt.append((Uhr.jetzt.timestamp() + 30, {TK: (5.0, 100.0)}))
    zu, fehler, _ = druecken(w)
    assert [a["stueck"] for a in w.zustand["notverkauf"]] == [3.0] and w.broker == 4.0, (w.zustand, fehler)
    w.b.ausfuehren()
    Uhr.weiter(330)
    mensch(w, 0.5)
    Uhr.weiter(330)
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -1.0, -1.0, 0.5, -3.0] and w.broker == 0.5 and not w.journal, (w.orders, w.journal, zu, fehler)
    print("OK 10: Kill-Switch neben zwei Verkäufen von eben -> der verlorene Notverkauf geht noch einmal raus")


# ================================================================ Zustandsdatei und Neustart
def test_11_freigabe_in_der_zustandsdatei_unbrauchbar():
    """Ein Mensch hat Stücke des Bots verkauft, und der kauft erst wieder, wenn er es freigibt. Das steht in data/etf_modus.json. Dort hat jemand
    etwas geändert, und nach dem Neustart kann der Bot den Eintrag nicht mehr lesen. Er weiß also nicht, ob er kaufen darf: Er kauft nichts, sperrt
    und meldet es. Erst wenn der Mensch die Sperrdatei löscht, geht es weiter. Sonst kaufte er sofort, ohne Freigabe."""
    for unbrauchbar in ("ja", {TK: "verkauft"}, {TK: ["verkauft"]}):
        w = aufstocken()
        (w.ordner / "etf_modus.json").write_text(json.dumps({**w.zustand, "freigabe": unbrauchbar}), encoding="utf-8")
        w.neustart()
        w.tick(3)
        assert w.orders == [1.66] and w.sperre.exists() and meldung("Zustandsdatei unlesbar"), (unbrauchbar, w.orders, MELDUNGEN)
        w.sperre.unlink()
        w.tick(2)
        assert w.orders == [1.66, 3.34], (unbrauchbar, w.orders)
    print("OK 11: Freigabe nicht lesbar -> der Bot kauft nichts, bis ein Mensch nachgesehen hat")


def test_12_kill_waehrend_der_ersten_suche_und_wieder_start():
    """Gleich nach dem Start sucht der Bot nach vergessenen Verkäufen. Genau dabei drückt jemand den Kill-Switch, und der verkauft die 5 Stück. Heute
    hat der Bot noch nicht gehandelt. Drückt der Mensch am selben Tag auf Start, kauft er wieder. Sonst gälte der Tag als erledigt, weil eben noch
    alles zum Ziel passte, und der Bot kaufte erst am nächsten."""
    w = halten()
    w.neustart()
    historie = w.b.get_order_history

    def gedrueckt(*a, **k):
        w.b.get_order_history = historie
        w.e._stop_event.set()
        return historie(*a, **k)
    w.b.get_order_history = gedrueckt
    w.tick()
    zu, fehler, _ = druecken(w)
    assert w.orders == [5.0, -5.0] and zu == [TK] and not fehler, (w.orders, zu, fehler)
    w.e._stop_event.clear()
    w.tick(2)
    assert w.orders == [5.0, -5.0, 5.0], (w.orders, w.zustand)
    print("OK 12: Kill-Switch während der ersten Suche -> der Tag gilt nicht als erledigt")


def test_13_neustart_gleich_nachdem_der_bestand_wieder_stimmt():
    """Alles soll raus. Dem Bot fehlen 2 von 5 Stück, daneben liegen 4 eines Menschen, und er verkauft erst einmal die 3, die sicher ihm gehören. Der
    Mensch sagt: Die 2 waren meine. Jetzt darf der Bot auch den Rest verkaufen, aber gerade fehlt ein brauchbarer Kurs, und das Programm startet neu.
    Dann verkauft der Mensch noch eins. Das letzte, das sicher dem Bot gehört, geht noch heute raus. Sonst gälte der Tag nach dem Neustart als
    erledigt, und es bliebe bis morgen liegen."""
    w = gefragt(halten("tief"))
    w.tick(3)
    assert vom_bot(w) == 2.0 and w.zustand["erledigt"] and w.zustand["unsicher"], (w.orders, w.zustand)
    w.eigene(2.0)
    Boerse.schluss = 200.0
    w.tick()
    w.neustart()
    Boerse.schluss = None
    mensch(w, -1.0)
    w.tick(14)
    assert vom_bot(w) == 1.0 and w.broker == 2.0, (w.orders, w.broker, w.zustand, MELDUNGEN)
    print("OK 13: Neustart, gleich nachdem der Bestand wieder stimmt -> der Rest geht noch heute raus")


# ================================================================ Dashboard
def test_14_anzeige_ohne_geld_und_ohne_ticker():
    """Auf dem Konto ist kein Geld, oder zu einem ETF steht kein Ticker in den Einstellungen. Dann lässt sich kein Anteil ausrechnen, und das
    Dashboard zeigt keinen. Sonst antwortete es gar nicht mehr (Teilen durch null), oder es zeigte 0 %, obwohl der Bot Stücke hält."""
    w = Welt(bar=0.0)
    w.tick()
    zeile, = w.e._etf_modus().stand(w.s)["etfs"]
    assert (zeile["ziel_pct"], zeile["ist_pct"], zeile["stueck"]) == (16.7, None, 0.0), zeile
    w = halten()
    w.tick()
    zeile, = w.e._etf_modus().stand(w.s)["etfs"]
    assert (zeile["ist_pct"], zeile["stueck"]) == (50.0, 5.0), zeile
    zeile, = w.e._etf_modus().stand({**w.s, "etf_ticker": {}})["etfs"]
    assert (zeile["etf"], zeile["ticker"], zeile["ist_pct"]) == (ETF, "", None), zeile
    print("OK 14: das Dashboard zeigt keinen Anteil, wenn er sich nicht ausrechnen lässt")


def test_15_das_hindernis_verschwindet_mit_den_kursen():
    """Um 10 Uhr fehlen die Schlusskurse des Nasdaq, das steht im Dashboard. Zehn Minuten später sind sie da: Das Ziel ist 0, der Bot hält nichts, und
    es gibt nichts zu tun. Ab da steht dort kein Hindernis mehr. Sonst sähe es aus, als fehlten die Kurse noch."""
    w = Welt()
    Boerse.lage, Boerse.datenstand = "tief", em.date(2027, 1, 8)
    w.tick()
    assert "letzter Schluss ist vom 2027-01-08" in w.e._etf_modus().stand(w.s)["hindernis"], w.e._etf_modus().stand(w.s)
    Boerse.datenstand = None
    w.am("2027-01-12 10:11")
    stand = w.e._etf_modus().stand(w.s)
    assert stand["erledigt"] and stand["hindernis"] is None, stand
    print("OK 15: sind die Kurse da, steht im Dashboard kein Hindernis mehr")


def test_16_die_liste_der_papiere_kam_noch_nie_an():
    """Seit dem Start antwortet Trading 212 auf die Liste aller Papiere nur mit Fehlern. Ohne sie weiß der Bot nicht, ob hinter dem Ticker wirklich
    der ETF steckt: Er handelt nicht, und abends steht genau das in der Meldung. Sonst bräche jeder Durchlauf ab, und als Grund stünde dort nur
    „unbekannt“."""
    w = Welt()
    client = Trading212Client("schluessel", "geheim", "practice")
    client.get_instruments = nicht_erreichbar
    w.b.get_instrument_metadata, w.b.known_tickers = client.get_instrument_metadata, client.known_tickers
    w.am("2027-01-12 16:50", 3)
    w.am("2027-01-12 17:01")
    assert not w.orders and meldung("Grund: Die Instrumentenliste von Trading 212 ist nicht abrufbar"), (w.orders, MELDUNGEN)
    print("OK 16: Liste der Papiere nie angekommen -> kein Handel, und die Meldung am Abend sagt es")


# ================================================================ Passt das Depot zum Journal?
def test_17_aktiensplit_und_gleich_danach_kommt_das_depot_leer_an():
    """Aus 5 Stück zu 100 Euro werden 2,5 zu 200. Den neuen Einstandskurs zeigt das Depot erst nach neun Minuten, dann erkennt der Bot den Split. Eine
    Minute später kommt das Depot einmal leer an. Das ist ein Aussetzer, und er fragt niemanden. Sonst zählte er die neun Minuten davor mit, weil
    zufällig wieder genau 2,5 Stück fehlen, fragte sofort und kaufte nichts mehr."""
    w = halten()
    Boerse.kurs = 200.0
    w.b.pos[TK] = (2.5, 100.0)
    w.tick(9)
    w.b.pos[TK] = (2.5, 200.0)
    w.tick()
    assert w.journal == 2.5 and meldung("Aus 5 wurden 2.5 Stück") and not w.sperre.exists(), (w.journal, MELDUNGEN)
    w.b.stoerung = True
    w.tick()
    assert not w.sperre.exists() and not w.zustand.get("frage"), (w.zustand, MELDUNGEN)
    print("OK 17: nach einem Aktiensplit zählt der Bot fehlende Stücke von vorn")


def test_18_aktiensplit_und_verkauf_in_der_letzten_minute():
    """Heute soll alles raus, aber der Bot kommt erst um 16:59 Uhr dazu, in der letzten Minute des Handelsfensters. Genau da bemerkt er einen
    Aktiensplit, einmal mit mehr und einmal mit weniger Stücken. Er passt das Journal an und verkauft noch im selben Durchlauf. Sonst hielte er den
    Bestand eine Minute länger für ungeklärt, und alles bliebe bis zum nächsten Tag liegen."""
    for stueck in (10.0, 2.5):
        w = halten("tief")
        Boerse.kurs = 500.0 / stueck
        w.b.pos[TK] = (stueck, Boerse.kurs)
        w.am("2027-01-13 16:59", 3)
        assert w.orders == [5.0, -stueck] and not w.journal, (stueck, w.orders, w.journal, MELDUNGEN)
    print("OK 18: ein Aktiensplit hält den Verkauf nicht auf")


def test_19_fast_alles_zurueckgekauft():
    """Ein Mensch hat 2 der 10 Stück des Bots verkauft, und der Bot hat danach gefragt. Der Mensch kauft sie zurück, aber 0,015 weniger, und löscht
    die Sperrdatei. Nach drei Durchläufen ist es gut: Wegen so wenig fragt der Bot nicht noch einmal. Sonst sperrte er die Käufe gleich wieder, obwohl
    der Mensch gerade geantwortet hat."""
    w = halten(bar=2000.0)
    w.b.hand_sichtbar = False
    mensch(w, -2.0)
    w.tick(12)
    assert w.zustand["frage"] == TK and w.zustand["frage_depot"] == 8.0, w.zustand
    mensch(w, 1.985)
    w.sperre.unlink()
    w.tick(5)
    assert not w.sperre.exists() and w.zustand["frage"] is None and w.journal == 10.0, (w.zustand, w.journal, MELDUNGEN)
    print("OK 19: fast alles zurückgekauft -> keine zweite Frage")


def test_20_die_alte_frage_ist_nicht_mehr_lesbar():
    """Dem Bot fehlen 2 von 5 Stück, daneben liegen 4 eines Menschen. Was der damals eingetragen hatte, steht in data/etf_modus.json, aber jemand hat
    den Eintrag verdorben. Der Mensch löscht die Sperrdatei und verkauft noch eins. Der Bot fragt nach drei Durchläufen neu, mit den neuen Zahlen.
    Sonst bräche er die nächsten Durchläufe ab und fragte erst nach zehn."""
    for unbrauchbar in ([], 4.0, {"eigene": 4.0}, None):
        w = gefragt(halten())
        (w.ordner / "etf_modus.json").write_text(json.dumps({**w.zustand, "frage_datei": unbrauchbar}), encoding="utf-8")
        w.neustart()
        w.sperre.unlink()
        mensch(w, -1.0)
        w.tick(5)
        assert w.sperre.exists() and w.zustand["frage_depot"] == 6.0 and w.zustand["frage_datei"][0] == 4.0, (unbrauchbar, w.zustand)
    print("OK 20: die alte Frage ist nicht lesbar -> der Bot fragt neu")


def test_21_neue_frage_ohne_order_historie():
    """Der Mensch löscht die Sperrdatei und verkauft danach noch eins, und die Order-Historie antwortet gerade nicht. Der Bot fragt trotzdem nach drei
    Durchläufen neu. Sonst bräche er die nächsten Durchläufe ab und fragte erst nach zehn."""
    w = gefragt(halten())
    w.sperre.unlink()
    mensch(w, -1.0)
    w.b.historie_weg = True
    w.tick(5)
    assert w.sperre.exists() and w.zustand["frage_depot"] == 6.0, w.zustand
    print("OK 21: auch ohne Historie fragt der Bot neu")


def test_22_neue_frage_und_alles_soll_raus():
    """Dem Bot fehlen 2 von 5 Stück, daneben liegen 4 eines Menschen: Sicher dem Bot gehören 3. Am nächsten Tag soll alles raus. Der Mensch löscht die
    Sperrdatei und verkauft noch eins. Jetzt sind nur noch 2 sicher die des Bots, und die verkauft er. Sonst verkaufte er 3, so viele wie bei der
    ersten Frage, und eins davon gehörte dem Menschen."""
    w = gefragt(halten())
    Boerse.lage = "tief"
    Uhr.stelle("2027-01-14 10:00")
    w.sperre.unlink()
    mensch(w, -1.0)
    w.tick(5)
    assert w.orders == [5.0, -2.0, -1.0, -2.0] and w.broker == 4.0, (w.orders, w.zustand)
    print("OK 22: nach der neuen Frage verkauft der Bot nur, was jetzt noch sicher seins ist")


# ================================================================ Nach der Order
def test_23_nach_dem_kauf_ist_der_durchlauf_zu_ende():
    """Drei Sekunden nach der Order liegen die Stücke im Depot, und der Bot trägt sie ein. Damit ist der Durchlauf zu Ende. Sonst fragte er noch eine
    Viertelminute lang weiter, und so lange müsste auch der Kill-Switch warten."""
    w = Welt()
    beginn = Uhr.jetzt
    w.tick(abstand=0)
    assert w.journal == 1.66 and (Uhr.jetzt - beginn).total_seconds() < 6, (w.journal, Uhr.jetzt - beginn)
    print("OK 23: ist die Order gebucht, wartet der Bot nicht weiter")


def test_24_der_kauf_wird_ausgefuehrt_waehrend_der_rechner_schlaeft():
    """Der Kauf wartet den ganzen Nachmittag bei Trading 212 (Handel ausgesetzt). Über Nacht schläft der Rechner. Morgens wird die Order ausgeführt,
    und Sekunden später wacht er auf: Weder Depot noch Historie zeigen sie schon. Der Bot sieht erst ein paar Mal nach und findet sie. Sonst zählte er
    die Blicke vom Nachmittag mit, glaubte, sie sei verschwunden, und kaufte ein zweites Mal."""
    w = Welt()
    w.b.plan = ["wartet"]
    w.tick(60)
    assert len(w.b.offen) == 1 and w.b.nr == 1, w.b.offen
    Uhr.stelle("2027-01-13 10:00")
    w.b.depot_nach = w.b.historie_nach = 100.0
    w.b.ausfuehren()
    w.tick(8)
    assert w.orders == [1.66] and w.journal == w.broker == 1.66, (w.orders, w.journal, MELDUNGEN)
    print("OK 24: ein Kauf, der über Nacht wartet, geht nicht zweimal raus")


def test_25_antwort_gilt_auch_nach_einem_verkauf_im_anderen_etf():
    """Zwei ETFs. Ein Mensch hat 2 Stück des ersten verkauft, und der Bot hat danach gefragt. Am nächsten Tag verkauft der Bot einen Teil des zweiten.
    Dann löscht der Mensch die Sperrdatei: Die Zahlen zum ersten stimmen noch, und nach drei Durchläufen trägt der Bot die 2 aus. Sonst zöge er auch
    dort ab, was er im anderen verkauft hat, die Antwort passte nicht mehr, und er fragte noch einmal."""
    with zwei_etfs() as w:
        Zwei.soll = {ETF: 0.5, ETF2: 0.4}
        w.tick(4)
        w.b.hand_sichtbar = False
        mensch(w, -2.0)
        w.tick(12)
        assert w.zustand["frage"] == TK and w.zustand["frage_depot"] == 3.0, w.zustand
        Zwei.soll = {ETF: 0.5, ETF2: 0.2}
        w.am("2027-01-13 10:00", 3)
        assert w.b.orders[-1]["ticker"] == TK2 and w.b.orders[-1]["stueck"] < 0, w.b.orders
        w.sperre.unlink()
        w.tick(4)
        assert not w.sperre.exists() and (2.0, 100.0) in w.verkauft() and meldung(f"{TK} angepasst"), (w.verkauft(), w.zustand, MELDUNGEN)
    print("OK 25: ein Verkauf im anderen ETF ändert nichts an der offenen Frage")


def test_26_kill_verkauft_mehr_als_bei_der_frage_da_war():
    """Ein Mensch hat 4 der 5 Stück des Bots verkauft, und der Bot hat danach gefragt: Eins war noch da. Der Mensch kauft 3 zurück, und jemand drückt
    den Kill-Switch, der verkauft alle 4. Das fünfte fehlt weiter. Der Mensch löscht die Sperrdatei und startet neu: Im Depot liegt nichts, und das
    stimmt. Nach drei Durchläufen trägt der Bot das fünfte aus. Sonst hätte er mit weniger als null Stück gerechnet und fragte noch einmal."""
    w = halten()
    w.b.hand_sichtbar = False
    mensch(w, -4.0)
    w.tick(12)
    assert w.zustand["frage"] == TK and w.zustand["frage_depot"] == 1.0, w.zustand
    mensch(w, 3.0)
    druecken(w)
    assert not w.broker and w.journal == 1.0, (w.orders, w.journal)
    w.sperre.unlink()
    w.neustart()
    w.tick(4)
    assert sorted(w.verkauft()) == [(1.0, 100.0), (4.0, 100.0)] and not w.sperre.exists(), (w.verkauft(), w.zustand, MELDUNGEN)
    assert meldung(f"{TK} angepasst"), MELDUNGEN
    print("OK 26: nach dem Kill-Switch gilt die Antwort des Menschen sofort")


def test_27_antwort_auf_eine_frage_von_vor_dem_update():
    """Dem Bot fehlen 2 von 5 Stück, daneben liegen 4 eines Menschen. Gefragt hat danach noch eine ältere Fassung des Bots. Die hat sich nicht
    gemerkt, wie viele damals im Depot lagen. Nach dem Update soll alles raus, und er verkauft die 3, die sicher ihm gehören. Gleich darauf löscht der
    Mensch die Sperrdatei. Das gilt: Nach drei Durchläufen trägt der Bot die 2 aus. Sonst rechnete er, als hätte damals gar nichts dagelegen, und
    fragte noch einmal."""
    w = gefragt(halten())
    alt = w.zustand
    del alt["frage_depot"]
    (w.ordner / "etf_modus.json").write_text(json.dumps(alt), encoding="utf-8")
    w.neustart()
    Boerse.lage = "tief"
    Uhr.stelle("2027-01-14 10:00")
    w.tick(10)
    assert vom_bot(w) == 2.0 and w.broker == 4.0, (w.orders, w.zustand)
    w.sperre.unlink()
    w.tick(4)
    assert not w.journal and not w.sperre.exists() and meldung(f"{TK} angepasst"), (w.journal, w.zustand, MELDUNGEN)
    print("OK 27: eine Frage von vor dem Update -> die Antwort des Menschen gilt trotzdem")


if __name__ == "__main__":
    for name, test in sorted((n, t) for n, t in globals().items() if n.startswith(tuple(sys.argv[1:]) or "test_")):
        test()
    print("ALLE TESTS BESTANDEN")
