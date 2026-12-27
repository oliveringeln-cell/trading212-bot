"""Tests: Was der Bot in einem Durchlauf tut (Handelszeiten, Tagesdaten, Filter, Auswahl, Kurspruefung vor dem Kauf).
Echte Engine und echter Client vor einem nachgebauten Broker (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_zyklus.py   (aus dem Projektordner, venv aktiv)"""
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from bot_hilfen import (BERLIN, FAELLT, NEW_YORK, S, SIGNAL, STEIGT, UHR, Broker, Kurse, alle, be, bot, fehler, gemeldet,
                        geschlossen, kaufe, kaufsignal, kerzen, nah, trade)

AAA, BBB, CCC = "AAA_US_EQ", "BBB_US_EQ", "CCC_US_EQ"
FUENF = ("AAA", "BBB", "CCC", "DDD", "EEE")                       # 3-Monats-Rendite absteigend: Rang 100, 75, 50, 25, 0
WEG = be.MarketDataError("weg")
ALLE_RAENGE = {"swing_rs_top_pct": 100.0}


def lauf(x, **st) -> list:
    """Ein Durchlauf des Bots. Gibt zurueck, welche Titel dabei bestellt wurden."""
    vorher = len(x.b.kaeufe())
    x.e._tick({**x.st, **st})
    return [b["ticker"] for b in x.b.kaeufe()[vorher:]]


def anzeige(x, ticker=AAA) -> tuple:
    """Was das Dashboard zu diesem Titel zeigt: (Aktion, Begruendung)"""
    s = x.e.state.last_signals.get(ticker, {})
    return s.get("action"), s.get("reason", "")


def preis(x, ticker=AAA) -> float:
    return x.e.state.last_signals[ticker]["price"]


def geladen(x, quelle="1d", nur="") -> list:
    return [s for q, s in x.k.abrufe if q == quelle and s.startswith(nur)]


# ================================================================ Zeiten
def test_01_handelszeiten():
    """Handelszeiten auf die Minute: USA 9:30 bis 16:00 (New York), Xetra 9:00 bis 17:30 (Berlin), Wochenende zu"""
    e = bot(Broker())
    for markt, zone, zeit, soll in (
            ("US", NEW_YORK, "2026-03-10 09:29:00", (False, -1.0, 391.0)), ("US", NEW_YORK, "2026-03-10 09:30:00", (True, 0.0, 390.0)),
            ("US", NEW_YORK, "2026-03-10 15:59:30", (True, 389.5, 0.5)), ("US", NEW_YORK, "2026-03-10 16:00:00", (False, 390.0, 0.0)),
            ("EU", BERLIN, "2026-03-10 08:59:00", (False, -1.0, 511.0)), ("EU", BERLIN, "2026-03-10 09:00:00", (True, 0.0, 510.0)),
            ("EU", BERLIN, "2026-03-10 17:29:00", (True, 509.0, 1.0)), ("EU", BERLIN, "2026-03-10 17:30:00", (False, 510.0, 0.0)),
            ("US", NEW_YORK, "2026-03-13 12:00:00", (True, 150.0, 240.0)),                                         # Freitag
            ("US", NEW_YORK, "2026-03-14 12:00:00", (False, 0.0, 0.0)), ("EU", BERLIN, "2026-03-15 12:00:00", (False, 0.0, 0.0)),
            ("JP", NEW_YORK, "2026-03-10 12:00:00", (False, 0.0, 0.0))):
        UHR.stelle(zeit, zone)
        offen, seit, bis = e._session_minutes(markt)
        assert offen is soll[0] and nah(seit, soll[1]) and nah(bis, soll[2]), (markt, zeit, offen, seit, bis)


def test_02_kauffenster():
    """Gekauft wird fruehestens 30 Minuten nach Handelsbeginn und bis 30 Minuten vor Schluss"""
    for zeit, kauf in (("09:59:59", False), ("10:00:00", True), ("15:30:00", True), ("15:30:01", False), ("20:00:00", False)):
        UHR.stelle(f"2026-03-10 {zeit}")
        assert bool(lauf(kaufsignal())) is kauf, zeit
    UHR.stelle("2026-03-14 12:00:00")
    assert not lauf(kaufsignal({"swing_entry_delay_min": 0, "swing_entry_end_before_close_min": 0})), "nie am Wochenende, auch ohne Wartezeiten"


def test_03_nur_fertige_tageskerzen():
    """Die Kerze von heute zaehlt erst 20 Minuten nach Schluss ihrer Boerse, eine Kerze von morgen nie"""
    fertige = be.BotEngine._swing_completed_bars
    schluss = {"America/New_York": "16:20", **{f"Europe/{s}": "17:50" for s in ("Berlin", "Paris", "Amsterdam", "Rome", "Madrid", "Brussels", "Vienna")}}
    for name, zeit in schluss.items():
        zone = ZoneInfo(name)
        d = kerzen([1, 2, 3], bis="2026-03-10", zone=zone)
        UHR.stelle(f"2026-03-10 {zeit}", zone)
        assert len(fertige(d)) == 3, name
        UHR.vor(minutes=-1)
        assert len(fertige(d)) == 2 and fertige(d).index[-1].date() == date(2026, 3, 9), name
        for wann, soll in (("2026-03-11 00:05", 3), ("2026-03-09 23:00", 2)):
            UHR.stelle(wann, zone)
            assert len(fertige(d)) == soll, (name, wann)
    ohne_zone = d.tz_localize(None)
    for zeit, soll in (("17:50", 3), ("17:49", 2)):
        UHR.stelle(f"2026-03-10 {zeit}", BERLIN)
        assert len(fertige(ohne_zone)) == soll
    assert fertige(None) is None and len(fertige(d.iloc[:0])) == 0


def test_04_heute_in_deutschland():
    """'Heute' richtet sich nach Berlin: 19:30 Uhr in New York ist hier schon der naechste Tag"""
    e = bot(Broker())
    for zeit, tag in (("18:59", "2026-03-10"), ("19:00", "2026-03-11")):
        UHR.stelle(f"2026-03-10 {zeit}")
        assert e._today_str() == tag


# ================================================================ Tagesdaten
def test_05_tagesdaten_in_haeppchen():
    """Hoechstens 8 Titel je Durchlauf laden, jeden einmal am Tag. Gekauft wird erst, wenn alle bewertet sind"""
    namen = tuple(f"T{i:02d}" for i in range(20))
    x = kaufsignal(namen=namen)
    for anzahl, kauf in ((8, []), (16, []), (20, ["T00_US_EQ"]), (20, [])):
        assert lauf(x) == kauf and len(geladen(x, nur="T")) == anzahl, anzahl
    assert sorted(geladen(x, nur="T")) == sorted(namen)
    x.e.pause()
    UHR.vor(days=1)
    lauf(x)
    assert len(geladen(x, nur="T")) == 20 + 8 + 1, "neuer Tag: alles neu, die offene Position sofort"
    y = kaufsignal(namen=FUENF)
    assert lauf(y, swing_scan_batch=0) == [] and geladen(y, nur="A") == ["AAA"] and not geladen(y, nur="B")


def test_06_tagesdaten_fehlen():
    """Ein Titel ohne Tagesdaten haelt die anderen nicht auf"""
    for stoerung in (WEG, ValueError("kaputt"), kerzen(SIGNAL).iloc[:0]):
        x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
        x.k.tage["AAA"] = stoerung
        assert lauf(x) == [BBB] and anzeige(x) == ("ERROR", "Keine Tagesdaten (Yahoo)") and preis(x) == 0.0
    for tage in (30, 1):                                                  # Aktie erst seit Kurzem an der Boerse
        x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
        x.k.tage["AAA"] = kerzen(SIGNAL[-tage:])
        assert lauf(x) == [BBB] and f"Zu wenig Tagesdaten ({tage} <" in anzeige(x)[1] and preis(x) == 0.0


def test_07_neuer_versuch_nach_15_minuten():
    """Fehlgeschlagener Abruf: neuer Versuch nach mehr als 15 Minuten. Gelungener Abruf: erst am naechsten Tag"""
    for stoerung in (kerzen(SIGNAL).iloc[:0], ValueError("kaputt"), WEG):
        x = kaufsignal()
        heute = x.e._today_str()
        neu = lambda tag=heute: x.e._swing_needs_refresh("AAA", tag)
        assert neu() and not x.e._swing_attempted_today("AAA", heute)
        x.k.tage["AAA"] = stoerung
        assert x.e._swing_refresh_daily("AAA", x.st) is False and not neu() and x.e._swing_attempted_today("AAA", heute)
        UHR.vor(seconds=900)
        assert not neu()
        UHR.vor(seconds=1)
        assert neu()
    x.k.tage["AAA"] = kerzen(SIGNAL)
    assert x.e._swing_refresh_daily("AAA", x.st) is True and nah(x.e._swing_daily["AAA"]["close"].iloc[-1], SIGNAL[-1])
    UHR.vor(hours=5)
    assert not neu() and neu("2026-03-11") and not x.e._swing_attempted_today("AAA", "2026-03-11")


def test_08_heutige_kerze_zaehlt_nicht_mit():
    """Waehrend des Handels beruht das Signal auf der Kerze von gestern, nie auf der unfertigen von heute"""
    x = kaufsignal()
    x.k.tage["AAA"] = kerzen(SIGNAL + [150.0], bis="2026-03-10")
    x.k.tage["^GSPC"] = kerzen(STEIGT + [1.0], bis="2026-03-10")          # Index heute im freien Fall, aber noch nicht fertig
    assert lauf(x) == [AAA] and nah(x.e._swing_daily["AAA"]["close"].iloc[-1], SIGNAL[-1])


def test_09_kaputter_datensatz():
    """Ist ein Datensatz nicht auswertbar, steht das im Dashboard und die anderen Titel laufen weiter"""
    x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
    x.e._swing_attempt["AAA"] = (x.e._today_str(), UHR.jetzt, True)
    x.e._swing_daily["AAA"] = kerzen([1.0] * 70)[["close"]]                # aktuell, aber ohne Hoch, Tief und Indikatoren
    assert lauf(x) == [BBB] and anzeige(x)[0] == "ERROR" and "Bewertung fehlgeschlagen" in anzeige(x)[1] and preis(x) == 0.0


# ================================================================ Welche Titel ueberhaupt
def test_10_erlaubte_maerkte():
    """Gehandelt werden nur erlaubte Maerkte. Ohne Angabe gilt ein Titel als USA"""
    x = kaufsignal()
    x.wl[0]["market"] = "EU"
    x.k.tage["^GDAXI"] = kerzen(STEIGT)
    assert lauf(x) == [] and not geladen(x, nur="A"), "EU nicht erlaubt: nicht einmal laden"
    assert lauf(x, swing_allowed_markets=["EU", "US"]) == [AAA]
    del (y := kaufsignal()).wl[0]["market"]
    assert lauf(y) == [AAA]
    y = kaufsignal()
    y.wl.clear()
    assert lauf(y) == [] and not y.k.abrufe


def test_11_markt_einer_position():
    """Der Markt kommt aus der Watchlist, sonst aus dem Ticker (_US_EQ = USA, alles andere = EU)"""
    f = be.BotEngine._market_for
    assert (f("AAA_US_EQ", None), f("AAAd_EQ", None), f("AAA_US_EQ", {}), f("AAA_US_EQ", {"market": "EU"})) == ("US", "EU", "US", "EU")


def test_12_unbekannte_titel():
    """Titel, die Trading 212 nicht kennt, werden uebersprungen und einmal gemeldet"""
    x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
    del x.b.titel[AAA]
    assert lauf(x) == [BBB] and AAA not in x.e.state.last_signals and gemeldet("1 Ticker uebersprungen: AAA_US_EQ") == 1
    UHR.vor(hours=1)
    lauf(x)
    assert gemeldet("Ticker nicht gefunden") == 1 and sum(p.endswith("/instruments") for _, _, p, _ in x.b.anfragen) == 1


def test_13_titelverzeichnis_unvollstaendig():
    """Ist das Verzeichnis nicht abrufbar oder auffaellig kurz (unter 100), wird niemand ausgeschlossen, spaeter neu geprueft"""
    e = kaufsignal().e
    wl = [{"yf_symbol": "X", "t212_ticker": "X_US_EQ"}]
    voll = {f"T{i}" for i in range(100)}
    for antwort in (set(), None, set(list(voll)[:99]), WEG):
        e.client.known_tickers = lambda a=antwort: a if not isinstance(a, Exception) else (_ for _ in ()).throw(a)
        e._swing_validate_tickers(wl, S)
        assert not e._invalid_tickers and not e._swing_validated, antwort
    e.client.known_tickers = lambda: voll
    e._swing_validate_tickers(wl, S)
    assert e._invalid_tickers == {"X_US_EQ"} and e._swing_validated
    e.client = object()                                                   # Test-Clients ohne Verzeichnis: Pruefung entfaellt
    e._swing_validated = False
    e._swing_validate_tickers(wl, S)
    assert e._swing_validated


def test_14_offene_position_wird_nie_ausgeschlossen():
    """Ein Titel mit offener Position wird auch dann weiter verwaltet, wenn er im Verzeichnis fehlt"""
    x = kaufsignal()
    kaufe(x.e, x.b, AAA, 1.0, 100.0, 95.0)
    x.e.client.known_tickers = lambda: {f"T{i}" for i in range(150)}
    lauf(x)
    assert AAA not in x.e._invalid_tickers and gemeldet("nicht gefunden") == 0


def test_15_broker_kennt_den_titel_nicht():
    """Sagt der Broker bei der Order 'gibt es nicht' (404), wird der Titel bis zum Neustart nicht mehr versucht"""
    for text, danach in (("entity-not-found", []), ("andere Stoerung", [AAA])):
        x = kaufsignal()
        x.b.stoere("POST", "/limit", (404, text))
        x.b.stoere("POST", "/market", (404, text))
        assert lauf(x)[0] == AAA and anzeige(x)[0] == "ERROR" and text in anzeige(x)[1] and trade(x.e, AAA) is None and preis(x) == 0.0
        assert lauf(x) == danach, text
    x = kaufsignal()
    x.b.stoere("POST", "/limit", (403, "entity-not-found"))
    x.b.stoere("POST", "/market", (403, "entity-not-found"))
    lauf(x)
    assert lauf(x) == [AAA], "nur 404 heisst: gibt es nicht"


# ================================================================ Filter vor dem Kauf
def test_16_rang():
    """Rang 0 bis 100 nach 3-Monats-Rendite, getrennt je Markt. Gleich starke Titel bekommen denselben Rang"""
    e = bot(Broker())
    werte = {"A": 0.1, "B": 0.2, "C": 0.3, "D": 0.4, "E": 0.5, "X": 0.2, "Y": 0.2, "Z": 0.9, "NAN": float("nan")}
    e._swing_daily = {k: pd.DataFrame({"ret_lb": [0.7, v]}) for k, v in werte.items()}
    e._swing_daily.update(LEER=pd.DataFrame({"ret_lb": []}), OHNE=pd.DataFrame({"close": [1.0]}))
    usa = [{"yf_symbol": s, "market": "US"} for s in ("A", "B", "NAN", "LEER", "OHNE", "FEHLT")] + [{"yf_symbol": s} for s in "CDE"]
    eu = [{"yf_symbol": s, "market": "EU"} for s in "XYZ"]
    assert e._swing_ranks(usa + eu) == {"A": 0.0, "B": 25.0, "C": 50.0, "D": 75.0, "E": 100.0, "X": 0.0, "Y": 0.0, "Z": 100.0}
    assert e._swing_ranks(usa[:1]) == {"A": 100.0} and e._swing_ranks([]) == {}


def test_17_nur_die_staerksten():
    """Gekauft wird nur aus den staerksten 40 %, der staerkste Titel zuerst. Genau auf der Grenze zaehlt noch"""
    for top, soll in ((40.0, [AAA, BBB]), (25.0, [AAA, BBB]), (24.9, [AAA]), (50.0, [AAA, BBB, CCC])):
        x = kaufsignal({"swing_max_open_positions": 5, "swing_rs_top_pct": top}, namen=FUENF)
        x.wl.reverse()                                                    # Reihenfolge der Watchlist ist egal
        assert lauf(x) == soll, top
    assert "Relative Staerke zu schwach (Rang 25%)" in anzeige(x, "DDD_US_EQ")[1]
    x = kaufsignal()
    x.k.tage["AAA"] = kerzen(SIGNAL[-62:])                                # keine 3-Monats-Rendite: kein Rang
    assert lauf(x) == [] and "(Rang 0%)" in anzeige(x)[1]


def test_18_rendite_muss_positiv_sein():
    """Ist die 3-Monats-Rendite null oder negativ, wird nicht gekauft, auch wenn der Titel der staerkste ist"""
    for faktor, kauf in ((0.999, True), (1.0, False), (1.05, False)):
        x = kaufsignal()
        reihe = list(SIGNAL)
        reihe[-64] = reihe[-1] * faktor
        x.k.tage["AAA"] = kerzen(reihe)
        assert bool(lauf(x)) is kauf and ("negativ" in anzeige(x)[1]) is not kauf, faktor


def test_19_zu_wenig_bewegung():
    """Je Markt gilt eine eigene Mindest-Tagesspanne. Genau auf der Grenze (hier 4 %) zaehlt noch"""
    for grenze, kauf in (({"US": 4.0}, True), ({"US": 4.01}, False), ({"EU": 9.0}, True), ({}, True), (None, True), ({"US": None}, True)):
        x = kaufsignal({"swing_min_adr_pct_by_market": grenze})
        assert bool(lauf(x)) is kauf, grenze
        assert kauf or "zu traege fuer US (ADR 4.00% < 4.01%)" in anzeige(x)[1]


def test_20_marktfilter():
    """Gekauft wird nur, wenn der Index ueber seinem steigenden 50-Tage-Mittel schliesst"""
    faelle = {"steigt": (STEIGT, True), "faellt": (FAELLT, False), "Schluss unter dem Mittel": (STEIGT[:-1] + [100.0], False),
              "ueber dem Mittel, das aber faellt": (FAELLT[:-1] + [190.0], False), "56 Tage reichen": (STEIGT[:56], True),
              "55 Tage nicht": (STEIGT[:55], False), "Abruf scheitert": (None, False)}
    for name, (reihe, kauf) in faelle.items():
        x = kaufsignal()
        x.k.tage["^GSPC"] = kerzen(reihe) if reihe else WEG
        assert bool(lauf(x)) is kauf and ("Marktfilter AUS" in anzeige(x)[1]) is not kauf, name
    x = kaufsignal({"swing_index_sma": 2})
    for name, ende in (("Schluss genau auf dem Mittel", [1.0] * 8 + [5.0, 5.0]), ("Mittel gleich hoch wie vor einer Woche", [3.0] * 8 + [2.0, 4.0])):
        x.k.tage["^GSPC"], x.e._swing_regime = kerzen(ende), {}
        assert x.e._swing_regime_ok("US", x.st)[0] is False, name
    x.k.tage["^GSPC"], x.e._swing_regime = kerzen([130.0] * 8 + [120.0, 100.0, 98.0, 110.0, 100.0, 99.0, 99.0, 101.0]), {}
    assert x.e._swing_regime_ok("US", x.st)[0] is True, "verglichen wird mit dem Mittel vor 5 Handelstagen (99), nicht davor oder danach"


def test_21_marktfilter_abruf():
    """Der Marktfilter wird stuendlich neu berechnet, nach einem Fehler schon nach 5 Minuten"""
    x = kaufsignal()
    ok = lambda markt="US", **st: x.e._swing_regime_ok(markt, {**x.st, **st})
    assert ok() == (True, "Index ^GSPC: Schluss 144 ueber SMA50 132, SMA steigend"), ok()
    x.k.tage["^GSPC"] = WEG
    UHR.vor(seconds=3599)
    assert ok()[0] and len(geladen(x, nur="^")) == 1
    UHR.vor(seconds=1)
    assert ok() == (False, "Index ^GSPC nicht auswertbar: weg") and len(geladen(x, nur="^")) == 2
    x.k.tage["^GSPC"] = kerzen(FAELLT)
    UHR.vor(seconds=299)
    assert "nicht auswertbar" in ok()[1]
    UHR.vor(seconds=1)
    assert ok() == (False, "Index ^GSPC: Schluss 156 unter SMA50 168, SMA fallend"), ok()
    x.k.tage["^GDAXI"] = kerzen(STEIGT)
    assert ok("EU")[0] is True and ok()[0] is False, "je Markt ein eigener Index"


def test_22_marktfilter_ausgeschaltet():
    """Filter aus oder kein Index hinterlegt: kaufen ohne Indexabruf"""
    for st in ({"swing_market_filter_enabled": False}, {"swing_index_symbols": {"EU": "^GDAXI"}}, {"swing_index_symbols": None}):
        x = kaufsignal(st)
        assert lauf(x) == [AAA] and not geladen(x, nur="^"), st


def test_23_quartalszahlen():
    """Kein Kauf, wenn heute oder in den naechsten 3 Tagen Quartalszahlen kommen. Termin unbekannt: Filter ohne Wirkung"""
    for tage, kauf in ((-1, True), (0, False), (3, False), (4, True)):
        x = kaufsignal()
        x.k.termine["AAA"] = date(2026, 3, 10) + timedelta(days=tage)
        assert bool(lauf(x)) is kauf, tage
        assert kauf or anzeige(x) == ("HOLD", f"Setup ok, aber Quartalszahlen am {10 + tage}.03. (in {tage} Tag(en)) - kein Einstieg")
        assert kauf or not geladen(x, "5m"), "dann auch keinen Kurs abrufen"
    for unbekannt in (None, WEG, ValueError("kaputt")):
        x = kaufsignal()
        x.k.termine["AAA"] = unbekannt
        assert lauf(x) == [AAA], unbekannt
    x = kaufsignal({"swing_earnings_filter_enabled": False})
    x.k.termine["AAA"] = date(2026, 3, 11)
    assert lauf(x) == [AAA] and not geladen(x, "zahlen")


def test_24_quartalszahlen_einmal_am_tag():
    """Der Termin wird je Titel einmal am Tag abgefragt, auch wenn die Abfrage scheitert"""
    for wert in (date(2026, 3, 12), WEG):
        x = kaufsignal()
        x.k.termine["AAA"] = wert
        erwartet = None if wert is WEG else wert
        assert [x.e._swing_next_earnings("AAA", x.st) for _ in range(3)] == [erwartet] * 3 and geladen(x, "zahlen") == ["AAA"]
        UHR.vor(days=1)
        x.k.termine["AAA"] = date(2026, 6, 1)
        assert x.e._swing_next_earnings("AAA", x.st) == date(2026, 6, 1)


def test_25_zahlen_bei_offener_position():
    """Offene Position kurz vor Quartalszahlen: eine Warnung am Tag. Verkauft wird deshalb nicht"""
    x = kaufsignal()
    kaufe(x.e, x.b, AAA, 1.0, 105.0, 95.0)
    x.k.termine["AAA"] = date(2026, 3, 12)
    warnungen = lambda: gemeldet("Zahlen bei offener Position AAA_US_EQ")
    for _ in range(3):
        lauf(x)
    assert warnungen() == 1 and trade(x.e, AAA) and x.b.menge(AAA) == 1.0
    UHR.vor(days=1)
    lauf(x)
    assert warnungen() == 2
    UHR.vor(days=1)
    x.b.kurs(AAA, 90.0)                                                   # Stop im Markt loest aus
    lauf(x), lauf(x)
    assert trade(x.e, AAA) is None and warnungen() <= 3
    y = kaufsignal()
    kaufe(y.e, y.b, AAA, 1.0, 105.0, 95.0)
    y.b.titel[AAA]["kurs"] = 94.0
    y.k.termine["AAA"] = date(2026, 3, 12)
    n = warnungen()
    lauf(y)
    assert geschlossen(y.e) and warnungen() == n, "in diesem Durchlauf verkauft: keine Warnung mehr"


def test_26_termin_unlesbar():
    """Ist der Zahlen-Termin einer offenen Position unlesbar, arbeitet der Stop der anderen Positionen trotzdem"""
    x = kaufsignal(namen=("AAA", "BBB"))
    kaufe(x.e, x.b, AAA, 1.0, 105.0, 95.0)
    kaufe(x.e, x.b, BBB, 1.0, 105.0, 95.0)
    x.k.termine["AAA"] = "bald"
    x.b.titel[BBB]["kurs"] = 94.0
    lauf(x)
    assert trade(x.e, AAA) and trade(x.e, BBB) is None


def test_27_wiedereinstiegs_sperre():
    """Nach einem Verkauf 3 Tage kein neuer Kauf im selben Titel, andere Titel sind frei"""
    for sekunden, tage, soll in ((-60, 3, [BBB]), (0, 3, [AAA]), (-60, 0, [AAA]), (-86400, 2, [AAA]), (-2 * 86400 - 60, 1, [BBB])):
        UHR.stelle("2026-03-10 11:00:00")
        x = kaufsignal({**ALLE_RAENGE, "swing_reentry_cooldown_days": tage}, namen=("AAA", "BBB"))
        t = kaufe(x.e, x.b, AAA, 1.0, 100.0, 95.0)
        x.b.depot.clear()
        x.e.journal.log_exit(t["id"], exit_price=101.0, exit_reason="Test", t212_exit_order_id="2")
        UHR.vor(days=3, seconds=sekunden)
        assert lauf(x) == soll, (sekunden, tage)
        assert soll == [AAA] or anzeige(x) == ("HOLD", f"Setup ok, aber Wiedereinstiegs-Sperre ({tage} Tage nach letztem Trade)")


# ================================================================ Kaufen
def test_28_hoechstens_so_viele_positionen():
    """Nie mehr offene Positionen als erlaubt, auch wenn mehrere Titel gleichzeitig ausbrechen. Nie zweimal derselbe Titel"""
    for erlaubt, soll in ((1, [AAA]), (2, [AAA, BBB]), (3, [AAA, BBB, CCC])):
        x = kaufsignal({**ALLE_RAENGE, "swing_max_open_positions": erlaubt}, namen=("AAA", "BBB", "CCC"))
        assert lauf(x) == soll and lauf(x) == [], erlaubt
    y = kaufsignal({"swing_max_open_positions": 3})
    assert lauf(y) == [AAA] and lauf(y) == [] and anzeige(y) == ("HOLD", "Position bereits offen")


def test_29_geld_nur_einmal_verplanen():
    """Beim zweiten Kauf im selben Durchlauf zaehlt nur noch das Geld, das nach dem ersten uebrig ist"""
    x = kaufsignal({**ALLE_RAENGE, "swing_max_open_positions": 2}, geld=120.0, namen=("AAA", "BBB"))
    x.b.depot["FUELL0_US_EQ"] = [110.0, 10.0]                             # Rest des Kontos steckt in einer fremden Aktie
    assert lauf(x) == [AAA, BBB]
    eins, zwei = (b["quantity"] for b in x.b.kaeufe())
    rest = 120.0 - eins * 108.5 * 0.8
    assert eins == 1.12 and nah(zwei, int(rest * 0.99 / (108.5 * 1.003 * 0.8) * 100) / 100) and 0 < x.b.geld < 2.0


def test_30_ausbruch_pruefen():
    """Gekauft wird erst beim Ausbruch. Darunter wird gewartet, weit darueber ist es zu spaet"""
    x = kaufsignal()
    for kurs, kauf, text in ((x.trigger - 0.01, [], "Wartet auf Ausbruch"), (x.trigger + x.atr + 0.01, [], "verpasst"),
                             (x.stop - 1, [], "unter dem Stop"), (x.trigger + 0.01, [AAA], "Ausbruch")):
        x.k.jetzt["AAA"] = (kurs, 1.0)
        x.b.titel[AAA]["kurs"] = kurs
        assert lauf(x) == kauf and text in anzeige(x)[1], (kurs, anzeige(x))
        werte = x.e.state.last_signals[AAA]
        assert werte["action"] == ("BUY" if kauf else "HOLD") and nah(werte["price"], kurs)
        assert nah(werte["indicators"]["trigger"], x.trigger) and nah(werte["indicators"]["stop"], x.stop)


def test_31_anzeige_ohne_handel():
    """Ist die Boerse zu, zeigt das Dashboard trotzdem, was scharf ist und was nicht"""
    UHR.stelle("2026-03-10 20:00:00")
    x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
    x.k.tage["BBB"] = kerzen(FAELLT)
    assert lauf(x) == [] and not geladen(x, "5m")
    s = x.e.state.last_signals
    assert s[AAA]["action"] == "BUY" and s[AAA]["reason"].startswith("Scharf: ") and "RS-Rang 100%" in s[AAA]["reason"]
    assert nah(s[AAA]["price"], SIGNAL[-1]) and nah(s[AAA]["indicators"]["trigger"], x.trigger) and "rsi" in s[AAA]["indicators"]
    assert s[BBB]["action"] == "HOLD" and "Kein Aufwaertstrend" in s[BBB]["reason"] and nah(s[BBB]["price"], FAELLT[-1])


def test_32_alter_kurs():
    """Ein Kurs darf hoechstens 35 Minuten alt sein, sonst wird nicht gekauft"""
    for alter, kauf in ((35.0, True), (35.5, False)):
        x = kaufsignal()
        x.k.jetzt["AAA"] = (108.5, alter)
        assert bool(lauf(x)) is kauf and (anzeige(x)[0] == "SKIP") is not kauf, alter
    assert "veraltet (36 Min.)" in anzeige(x)[1]


def test_33_kein_kurs():
    """Kurs eines Titels nicht abrufbar oder kaputt: der naechste Kandidat kommt dran"""
    for stoerung in (WEG, ValueError("kaputt")):
        x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
        x.k.jetzt["AAA"] = stoerung
        assert lauf(x) == [BBB]


def test_34_der_naechste_rueckt_nach():
    """Scheidet der staerkste Titel aus (gesperrt, Quartalszahlen, alter Kurs, Boerse zu), kommt der naechste dran"""
    def gesperrt(x):
        x.e._no_fill_until[AAA] = UHR.jetzt + 60

    def quartalszahlen(x):
        x.k.termine["AAA"] = date(2026, 3, 11)

    def alter_kurs(x):
        x.k.jetzt["AAA"] = (108.5, 60.0)

    def boerse_zu(x):
        UHR.stelle("2026-03-10 14:00:00")                                 # in Frankfurt ist es 19 Uhr
        x.wl[0]["market"] = "EU"
        x.k.tage["^GDAXI"] = kerzen(STEIGT)
    for grund in (gesperrt, quartalszahlen, alter_kurs, boerse_zu):
        x = kaufsignal({**ALLE_RAENGE, "swing_allowed_markets": ["EU", "US"]}, namen=("AAA", "BBB"))
        grund(x)
        assert lauf(x) == [BBB], grund.__name__
        assert nah(preis(x), 108.5 if grund is alter_kurs else SIGNAL[-1]), "das Dashboard zeigt den letzten bekannten Kurs"


def test_35_hoechstens_6_kurse_je_durchlauf():
    """Je Durchlauf werden hoechstens 6 Kandidaten geprueft, die staerksten zuerst"""
    namen = tuple(f"T{i}" for i in range(8))
    x = kaufsignal(ALLE_RAENGE, namen=namen)
    for n in namen:
        x.k.jetzt[n] = (107.0, 1.0)                                       # noch kein Ausbruch
    assert lauf(x) == [] and geladen(x, "5m") == [f"T{i}" for i in range(6)]
    lauf(x, swing_max_trigger_checks=0)
    assert len(geladen(x, "5m")) == 7, "mindestens einer"


def test_36_pause_nach_nicht_ausgefuehrter_order():
    """Wurde eine Order nicht ausgefuehrt, ist der Titel 30 Minuten gesperrt. Andere Titel sind frei"""
    x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
    x.b.limit_nach_s = 9999.0
    versucht = lauf(x)
    UHR.vor(minutes=1)
    assert versucht + lauf(x) == [AAA, BBB] and not x.b.depot             # beide genau einmal versucht, keiner ausgefuehrt
    x.b.limit_nach_s = 0.0
    gesperrt_bis = dict(x.e._no_fill_until)
    UHR.jetzt = gesperrt_bis[AAA] - 60
    assert lauf(x) == []
    UHR.jetzt = gesperrt_bis[AAA] + 1
    assert lauf(x) == [AAA]


def test_37_ein_fehler_haelt_die_anderen_nicht_auf():
    """Scheitert die Verwaltung einer Position, arbeitet der Stop der anderen trotzdem. Der Fehler steht im Dashboard"""
    for art, text in ((be.Trading212ApiError("Broker klemmt", 500), "Broker klemmt"), (WEG, "weg"), (ValueError("kaputt"), None)):
        b = Broker()
        e = bot(b)
        for t in (AAA, BBB):
            kaufe(e, b, t, 1.0, 100.0, 95.0)
            b.titel[t]["kurs"] = 94.0
        echt = e._manage_swing_trade

        def gestoert(tr, *a):
            if tr["ticker"] == BBB:
                raise art
            return echt(tr, *a)
        e._manage_swing_trade = gestoert
        e._tick(S)
        assert trade(e, AAA) is None and trade(e, BBB), text
        s = e.state.last_signals.get(BBB)
        assert (s is None) if text is None else (s["action"] == "ERROR" and text in s["reason"] and s["price"] == 0.0)


def test_38_erst_verkaufen_dann_kaufen():
    """Verkaeufe kommen vor Kaeufen: Der frei gewordene Platz wird im selben Durchlauf genutzt"""
    x = kaufsignal(ALLE_RAENGE, namen=("AAA", "BBB"))
    kaufe(x.e, x.b, BBB, 1.0, 100.0, 95.0)
    x.b.titel[BBB]["kurs"] = 94.0
    assert lauf(x) == [AAA] and [b["ticker"] for b in x.b.verkaeufe()] == [BBB]


def test_39_neue_einstellungen_gelten_sofort():
    """Geaenderte Einstellungen gelten ab dem naechsten Durchlauf, ohne Neustart"""
    x = kaufsignal()
    assert lauf(x, swing_rsi_max=41.0) == [] and "RSI" in anzeige(x)[1]
    assert lauf(x) == [AAA]


# ================================================================ Echtzeitkurs (Twelve Data)
def test_40_echtzeit_gegenpruefung():
    """USA: Direkt vor dem Kauf wird der Echtzeitkurs geprueft. Er entscheidet und bestimmt die Preisgrenze"""
    x = kaufsignal()
    x.e._td_key = "k"
    x.k.echtzeit["AAA"] = (108.7, 0.1)
    x.b.titel[AAA]["kurs"] = 108.7
    assert lauf(x) == [AAA] and nah(x.b.kaeufe()[0]["limitPrice"], round(108.7 * 1.003, 2)) and geladen(x, "twelvedata") == ["AAA"]
    t = trade(x.e, AAA)
    assert t["signal_price"] == 108.7 and nah(t["data_age_min"], 0.1)
    x = kaufsignal()
    x.e._td_key = "k"
    x.k.echtzeit["AAA"] = (107.0, 0.1)
    assert lauf(x) == [] and "Echtzeit-Kurs bestaetigt Ausbruch nicht" in anzeige(x)[1] and x.e.state.last_signals[AAA]["price"] == 107.0
    for wert, limit in (((107.0, 35.5), 108.5), ((108.6, 35.0), 108.6), (WEG, 108.5), (ValueError("kaputt"), 108.5)):
        x = kaufsignal()                                                  # Echtzeitkurs alt oder nicht da: Yahoo-Kurs gilt
        x.e._td_key = "k"
        x.k.echtzeit["AAA"] = wert
        assert lauf(x) == [AAA] and nah(x.b.kaeufe()[0]["limitPrice"], round(limit * 1.003, 2)), wert
    x = kaufsignal()
    x.k.echtzeit["AAA"] = (107.0, 0.1)
    assert lauf(x) == [AAA] and not geladen(x, "twelvedata"), "ohne Schluessel wird nichts abgefragt"


def test_41_letzter_kurs():
    """Der Kurs kommt von Yahoo. Nur bei US-Titeln springt Twelve Data ein, wenn Yahoo ausfaellt oder zu alt ist"""
    e, k = bot(Broker(), kurse := Kurse()), kurse
    e._td_key = "k"
    k.echtzeit["AAA"] = (50.0, 2.0)
    for yahoo, markt, soll in (((40.0, 5.0), "US", (40.0, 5.0)), ((40.0, 35.0), "US", (40.0, 35.0)), ((40.0, 36.0), "US", (50.0, 2.0)),
                               ((40.0, 36.0), "EU", (40.0, 36.0)), (WEG, "US", (50.0, 2.0))):
        k.jetzt["AAA"] = yahoo
        e._td_recent = []
        kurs, alter = e._swing_last_price("AAA", S, markt)
        assert kurs == soll[0] and nah(alter, soll[1], 1e-3), (yahoo, markt)
    assert fehler(be.MarketDataError, e._swing_last_price, "AAA", S, "EU") is WEG
    assert fehler(be.MarketDataError, e._swing_last_price, "AAA", S) is WEG, "ohne Angabe gilt EU"
    k.echtzeit["AAA"] = WEG
    assert fehler(be.MarketDataError, e._swing_last_price, "AAA", S, "US") is WEG
    k.jetzt["AAA"] = (40.0, 60.0)
    assert nah(e._swing_last_price("AAA", S, "US")[1], 60.0, 1e-3)
    for alter, soll in ((59.0, 50.0), (60.0, 40.0), (61.0, 40.0)):
        k.echtzeit["AAA"] = (50.0, alter)
        assert e._swing_last_price("AAA", S, "US")[0] == soll, "nur wenn der Echtzeitkurs juenger ist"


def test_42_echtzeit_budget():
    """Hoechstens 7 Echtzeit-Abrufe je Minute und 700 am Tag (Gratis-Grenze). Am naechsten Tag geht es weiter"""
    e, k = bot(Broker(), kurse := Kurse()), kurse
    k.echtzeit["AAA"] = (50.0, 0.0)
    holen = lambda st=S: e._td_quote("AAA", st)
    assert holen() is None and not k.abrufe, "kein Schluessel"
    e._td_key = "k"
    assert [holen() for _ in range(9)] == [(50.0, 0.0)] * 7 + [None] * 2 and len(k.abrufe) == 7
    UHR.vor(seconds=59)
    assert holen() is None
    UHR.vor(seconds=1)
    assert holen() == (50.0, 0.0)
    eng = {**S, "twelvedata_daily_budget": 10}
    n = 8
    while n < 10:
        UHR.vor(seconds=61)
        assert holen(eng), n
        n += 1
    UHR.vor(seconds=61)
    assert holen(eng) is None and len(k.abrufe) == 10
    UHR.vor(days=1)
    assert holen(eng) == (50.0, 0.0)
    k.echtzeit["AAA"] = WEG
    assert holen() is None and e._td_count == 2, "auch ein gescheiterter Abruf zaehlt"


if __name__ == "__main__":
    alle(globals(), "Durchlauf")
