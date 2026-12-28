"""Tests: Einstiegsregeln der Swing-Strategie (jede Regel genau an ihrer Grenze) und die Indikatoren dahinter.
Handgemachte Tageskerzen (tests/bot_hilfen.py). Kein Netz, kein Konto.
Start:  python tests/test_bot_einstieg.py   (aus dem Projektordner, venv aktiv)"""
import pandas as pd
from bot_hilfen import NEW_YORK, S, SIGNAL, alle, kerzen, nah

from app.indicators import add_swing_indicators, atr, ema, rsi
from app.strategy.base import SignalAction
from app.strategy.swing_pullback import SwingPullbackStrategy, SwingSetup

STRATEGIE = SwingPullbackStrategy({**S, "swing_max_chase_atr": 0.5})


# ================================================================ Das Muster, das passt
def muster(n: int = 60, tief: dict = None, hoch: dict = None, **letzte) -> pd.DataFrame:
    """60 Tageskerzen, die alle Regeln erfuellen. Glatte Zahlen, damit man die Grenzen im Kopf nachrechnen kann:
    EMA9 = 100, EMA21 = 98, SMA50 = 95 (steigend), ATR = 2. Signalkerze: Tief 99,5 / Schluss 101 / Hoch 102.
    Ruecksetzer: Tief 98,5 vor 2 Tagen, davor ein Hoch bei 105. tief/hoch = {Tage zurueck: Wert}, letzte = letzte Kerze."""
    d = pd.DataFrame({"close": 101.0, "high": 102.0, "low": 101.5, "ema_f": 100.0, "ema_m": 98.0, "ema_trail": 100.0,
                      "sma_trend": 94.0, "atr": 2.0, "rsi": 55.0, "adr_pct": 3.0, "ret_lb": 0.2},
                     index=pd.bdate_range(end="2026-03-09", periods=n).tz_localize(NEW_YORK))

    def setze(spalte, tage, wert):
        d[spalte] = [wert if len(d) - 1 - i == tage else x for i, x in enumerate(d[spalte])]
    for tage, wert in {0: 99.5, 2: 98.5, **(tief or {})}.items():
        setze("low", tage, wert)
    for tage, wert in {8: 105.0, **(hoch or {})}.items():
        setze("high", tage, wert)
    for spalte, wert in {"sma_trend": 95.0, **letzte}.items():
        setze(spalte, 0, wert)
    return d


def scharf(d, st=None) -> SwingSetup:
    return (SwingPullbackStrategy(st) if st else STRATEGIE).evaluate(d)


def test_01_muster_ist_scharf():
    """Das Muster ergibt ein scharfes Setup: Ausloeser 0,05 % ueber dem Hoch, Stop 0,1 ATR unter dem Ruecksetzer-Tief"""
    x = scharf(muster())
    assert x.armed and nah(x.trigger, 102 * 1.0005) and nah(x.stop, 98.3), x
    assert (x.atr, x.close, x.ret_lookback, x.bar_date) == (2.0, 101.0, 0.2, "2026-03-09") and x.reason.startswith("Pullback-Setup")
    assert x.metrics == {"rsi": 55.0, "adr_pct": 3.0, "ema_f": 100.0, "ema_m": 98.0, "sma_trend": 95.0, "pullback_depth_atr": 3.25,
                         "stop_dist_atr": 1.88, "stop_dist_pct": 3.68}, x.metrics
    assert nah(scharf(muster(low=97.0, high=101.5)).stop, 96.8), "Tief der Signalkerze liegt tiefer: das zaehlt"
    d = muster(rsi=55.5555, adr_pct=3.33333, ema_f=100.123456, ema_m=98.123456, sma_trend=95.123456)
    x = scharf(d).metrics
    assert [x[k] for k in ("rsi", "adr_pct", "ema_f", "ema_m", "sma_trend")] == [55.6, 3.33, 100.1235, 98.1235, 95.1235], "lesbar gerundet"
    d = muster()
    d[["close", "high", "low", "ema_f", "ema_m", "ema_trail", "sma_trend", "atr"]] /= 10
    x = scharf(d)
    assert x.armed and nah(x.stop, 9.83) and x.metrics["stop_dist_atr"] == 1.88, "dieselben Regeln fuer eine Aktie zu 10 statt 100"


def test_02_jede_regel_an_ihrer_grenze():
    """Jede Einstiegsregel gilt genau bis zu ihrer Grenze: gerade noch erlaubt und gerade nicht mehr"""
    oben = dict(ema_f=100.0, ema_m=101.5, tief={0: 100.0, 2: 99.6})      # EMA21 hoch, damit nur die SMA50 entscheidet
    faelle = [
        # Aufwaertstrend
        (dict(sma_trend=100.99, **oben), True, ""), (dict(sma_trend=101.0, **oben), False, "Aufwaertstrend"),
        (dict(ema_m=95.01), True, ""), (dict(ema_m=95.0), False, "Aufwaertstrend"),
        (dict(sma_trend=94.0), False, "fallend"), (dict(sma_trend=94.01), True, ""),
        # genug Bewegung, RSI-Bereich
        (dict(adr_pct=1.5), True, ""), (dict(adr_pct=1.49), False, "Zu traege"),
        (dict(rsi=40.0), True, ""), (dict(rsi=39.9), False, "RSI"), (dict(rsi=72.0), True, ""), (dict(rsi=72.1), False, "RSI"),
        # Ruecksetzer beruehrt die EMA9 (bis 0,5 ATR darueber) in den letzten 5 Kerzen
        (dict(tief={0: 101.01, 2: 101.5, 4: 101.0}, close=101.5, high=103.0), True, ""),
        (dict(tief={0: 101.01, 2: 101.5, 4: 101.01}, close=101.5, high=103.0), False, "Kein Ruecksetzer"),
        (dict(tief={0: 101.01, 2: 101.5, 5: 99.0}, close=101.5, high=103.0), False, "Kein Ruecksetzer"),
        # aber nicht mehr als 1 ATR unter die EMA21
        (dict(tief={2: 96.0}, close=100.5, high=100.7), True, ""), (dict(tief={2: 95.99}, close=100.5, high=100.7), False, "EMA21"),
        (dict(tief={5: 90.0}), True, ""),
        # Signalkerze: Schluss ueber der EMA9, hoechstens 1,5 ATR darueber, hoechstens 2,5 ATR gross
        (dict(close=100.0), False, "nicht ueber EMA9"), (dict(close=100.01), True, ""),
        (dict(close=103.0, high=103.0), True, ""), (dict(close=103.01, high=103.1), False, "ueberdehnt"),
        (dict(tief={0: 98.0}, high=103.0), False, "Stop zu weit"), (dict(tief={0: 97.99}, high=103.0), False, "zu gross"),
        # Stop hoechstens 2,5 ATR vom Ausloeser entfernt
        (dict(tief={0: 99.5, 2: 98.0}, high=102.7), True, ""), (dict(tief={0: 99.5, 2: 98.0}, high=102.8), False, "Stop zu weit"),
    ]
    for aenderung, soll, grund in faelle:
        x = scharf(muster(**aenderung))
        assert x.armed is soll and grund in x.reason, (aenderung, x.reason)
    ohne_puffer = {**S, "swing_trigger_buffer_pct": 0.0, "swing_stop_buffer_atr": 0.0}
    assert scharf(muster(tief={0: 99.5, 2: 98.0}, high=103.0), ohne_puffer).armed, "Stop genau 2,5 ATR (5,00) entfernt: noch erlaubt"


def test_03_tiefe_des_ruecksetzers():
    """Der Ruecksetzer muss mindestens 0,8 ATR tief sein, gemessen am Hoch der letzten 15 Kerzen"""
    alle_flach = {tage: 101.0 for tage in range(20)}
    flach = lambda **h: scharf(muster(atr=2.5, tief={0: 100.25, 2: 100.5}, hoch={**alle_flach, **{int(k[1:]): v for k, v in h.items()}}, high=101.0))
    assert flach(t8=102.25).armed                                         # (102,25 - 100,25) / 2,5 = genau 0,8 ATR
    x = flach(t8=102.24)
    assert not x.armed and "zu flach" in x.reason and x.metrics["pullback_depth_atr"] == 0.8, x
    assert flach(t14=102.25).armed and not flach(t15=102.25).armed        # aelter als 15 Kerzen: zaehlt nicht mehr


def test_04_fenster_des_ruecksetzers():
    """Wie viele Kerzen als Ruecksetzer zaehlen, steht in den Einstellungen, mindestens aber 2"""
    for kerzen_zahl, stop in ((0, 98.8), (1, 98.8), (2, 98.8), (3, 98.3), (5, 98.3)):          # Tief 99,0 gestern, 98,5 vorgestern
        x = scharf(muster(tief={1: 99.0}), {**S, "swing_pullback_bars": kerzen_zahl})
        assert x.armed and nah(x.stop, stop), (kerzen_zahl, x)


def test_05_trend_vor_einer_woche():
    """Steigend heisst: SMA50 hoeher als vor 5 Handelstagen. Andere Tage zaehlen nicht"""
    d = muster()
    for tage, wert, soll in ((5, 95.0, False), (4, 99.0, True), (6, 99.0, True), (5, 94.99, True)):
        x = d.copy()
        x.iloc[-1 - tage, x.columns.get_loc("sma_trend")] = wert
        assert scharf(x).armed is soll, (tage, wert)


def test_06_mindestabstand_des_stops():
    """Liegt der Stop naeher als 0,7 ATR am Ausloeser, wird er auf 0,7 ATR gesetzt (sonst reisst ihn das Rauschen)"""
    eng = lambda tiefstes: muster(tief={0: tiefstes, 2: tiefstes}, close=100.5, high=101.0)
    x = scharf(eng(100.3))                                               # Ausloeser 101,05, Stop waere 100,1
    assert x.armed and nah(x.trigger - x.stop, 1.4) and x.metrics["stop_dist_atr"] == 0.7 and x.metrics["stop_dist_pct"] == 1.39
    x = scharf(eng(99.8))                                                # Stop 99,6 liegt weit genug weg
    assert x.armed and nah(x.stop, 99.6) and nah(x.trigger, 101 * 1.0005)


def test_07_zu_wenig_oder_kaputte_daten():
    """Unter 60 Kerzen, fehlende oder unsinnige Indikatoren: kein Setup, kein Absturz"""
    assert scharf(muster(60)).armed and "Zu wenig" in scharf(muster(59)).reason and "(0 <" in scharf(None).reason
    for spalte in ("close", "high", "low", "atr", "sma_trend", "ema_f", "ema_m", "rsi", "adr_pct"):
        x = scharf(muster(**{spalte: float("nan")}))
        assert not x.armed and "unvollstaendig" in x.reason and x.bar_date == "2026-03-09", spalte
    assert not scharf(muster(atr=0.0)).armed
    for kaputt in ("kaputt", None):
        d = muster()
        d["close"] = d["close"].astype(object)
        d.iloc[-1, d.columns.get_loc("close")] = kaputt
        assert "unvollstaendig" in scharf(d).reason, kaputt
    d = muster()
    d.index = d.index.strftime("%Y-%m-%d")
    assert scharf(d).armed and scharf(d).bar_date == "2026-03-09", "Datum als Text statt als Zeitstempel"
    x = scharf(muster(ret_lb=float("nan")))
    assert x.armed and x.ret_lookback is None, "Rendite fehlt: das prueft erst der Rang-Filter"
    klein = {**S, "swing_sma_trend": 20}
    assert scharf(muster(30), klein).armed and not scharf(muster(29), klein).armed


# ================================================================ Ausloeser
def test_08_ausloeser():
    """Gekauft wird ab dem Ausloeser bis 0,5 ATR darueber. Darunter warten, darueber ist der Zug abgefahren"""
    x = SwingSetup(True, "", trigger=100.0, stop=96.0, atr=2.0)
    for kurs, kaufen, text in ((99.99, False, "Wartet"), (100.0, True, "Ausbruch"), (101.0, True, "Ausbruch"), (101.01, False, "verpasst"),
                               (96.01, False, "Wartet"), (96.0, False, "unter dem Stop"), (90.0, False, "unter dem Stop")):
        ok, warum = STRATEGIE.check_trigger(x, kurs)
        assert ok is kaufen and text in warum, (kurs, warum)
    for fehlt in (dict(armed=False), dict(trigger=None), dict(stop=None), dict(atr=None)):
        y = SwingSetup(**{**dict(armed=True, reason="", trigger=100.0, stop=96.0, atr=2.0), **fehlt})
        assert STRATEGIE.check_trigger(y, 100.5) == (False, "Kein scharfes Setup"), fehlt


# ================================================================ Ausstieg bei Trendbruch
def test_09_trendbruch():
    """Verkauft wird bei Schlusskurs unter der EMA10. Genau auf der Linie wird gehalten"""
    for schluss, raus in ((99.99, True), (100.0, False), (101.0, False)):
        ok, warum, tag = STRATEGIE.trend_exit(muster(close=schluss))
        assert ok is raus and tag == "2026-03-09" and ("unter EMA10" in warum) is raus, schluss
    bruch = muster(close=99.0)
    for einstieg, raus in (("2026-03-10", False), ("2026-03-09", True), ("2026-03-06", True), (None, True)):
        assert STRATEGIE.trend_exit(bruch, entry_date=einstieg)[0] is raus, einstieg
    for kaputt in (muster(close=float("nan")), muster(ema_trail=float("nan"))):
        ok, warum, tag = STRATEGIE.trend_exit(kaputt)
        assert ok is False and "unvollstaendig" in warum and tag == "2026-03-09"
    assert STRATEGIE.trend_exit(None)[0] is False and STRATEGIE.trend_exit(bruch.iloc[-2:]) == (False, "zu wenig Daten", None)
    assert STRATEGIE.trend_exit(bruch.iloc[-3:])[0] is True


def test_10_signal_schnittstelle():
    """Die allgemeine Strategie-Schnittstelle liefert dieselben Entscheidungen als BUY, SELL oder HOLD"""
    s = STRATEGIE.generate_signal(muster(), False)
    assert s.action == SignalAction.BUY and s.price == 101.0 and nah(s.indicators["stop"], 98.3) and s.indicators["trigger"] > 102
    s = STRATEGIE.generate_signal(muster(rsi=80.0), False)
    assert s.action == SignalAction.HOLD and "RSI" in s.reason and "stop" not in s.indicators and s.indicators["rsi"] == 80.0
    s = STRATEGIE.generate_signal(muster(close=99.0), True)
    assert s.action == SignalAction.SELL and s.price == 99.0
    assert STRATEGIE.generate_signal(muster(), True).action == SignalAction.HOLD
    assert STRATEGIE.generate_signal(muster().iloc[:0], False).price == 0.0


# ================================================================ Indikatoren gegen einfache Handrechnung
def glatt(werte: list, alpha: float) -> list:
    """Gleitendes Mittel nach Lehrbuch: neuer Wert zaehlt alpha, der alte Mittelwert den Rest."""
    aus = [werte[0]]
    for w in werte[1:]:
        aus.append(alpha * w + (1 - alpha) * aus[-1])
    return aus


ZACKEN = [100.0, 102.0, 101.0, 104.0, 103.5, 107.0, 106.0, 105.0, 108.0, 109.0, 107.0, 110.0, 111.0, 109.5, 112.0, 113.0, 110.0, 114.0,
          115.0, 113.0, 116.0, 114.5]


def test_11_ema_und_rsi():
    """EMA und RSI stimmen mit der Handrechnung ueberein. Vor 14 Tagen gilt der RSI als neutral (50)"""
    assert ema(pd.Series([1.0, 2.0, 3.0]), 3).tolist() == [1.0, 1.5, 2.25]
    s = pd.Series(ZACKEN)
    assert all(nah(a, b, 1e-9) for a, b in zip(ema(s, 9), glatt(ZACKEN, 0.2)))
    schritt = [b - a for a, b in zip(ZACKEN, ZACKEN[1:])]
    auf, ab = glatt([max(x, 0.0) for x in schritt], 1 / 14), glatt([max(-x, 0.0) for x in schritt], 1 / 14)
    r = rsi(s)
    assert (r.iloc[:14] == 50.0).all()
    for i in range(14, len(ZACKEN)):
        assert nah(r.iloc[i], 100 - 100 / (1 + auf[i - 1] / ab[i - 1]), 1e-9), i
    assert (rsi(pd.Series([float(i) for i in range(20)])) == 50.0).all(), "nur steigend: nicht durch 0 teilen"
    assert nah(rsi(pd.Series([20.0 - i for i in range(20)])).iloc[-1], 0.0)


def test_12_atr():
    """Die Tagesspanne (ATR) beruecksichtigt Kursspruenge ueber Nacht nach oben und unten"""
    d = pd.DataFrame({"high": [10.0, 15.0, 9.0, 9.5], "low": [9.0, 14.0, 8.0, 9.0], "close": [9.5, 14.5, 8.5, 9.2]})
    soll = glatt([1.0, 5.5, 6.5, 1.0], 1 / 2)                            # Spanne 1, Sprung 15-9,5, Sprung 14,5-8, Hoch 9,5-8,5
    ist = atr(d, 2)
    assert pd.isna(ist.iloc[0]) and all(nah(a, b, 1e-9) for a, b in zip(ist.iloc[1:], soll[1:]))
    lang = kerzen(ZACKEN, spanne=0.01)
    assert atr(lang).isna().sum() == 13 and nah(atr(lang).iloc[-1], atr(lang, 14).iloc[-1], 0)


def test_13_alle_indikatoren_der_strategie():
    """Alle Spalten der Strategie stimmen: EMA9, EMA21, EMA10, SMA50, ATR14, RSI14, Tagesspanne 20, Rendite 63 Tage"""
    roh = kerzen(SIGNAL, spanne=0.02)
    roh["high"] = roh["high"] + [i % 3 for i in range(len(roh))]         # ungleiche Spannen
    vorher = roh.copy()
    d = add_swing_indicators(roh, S)
    assert roh.equals(vorher), "Eingabe bleibt unveraendert"
    c, letzter = SIGNAL, len(SIGNAL) - 1
    for spalte, tage in (("ema_f", 9), ("ema_m", 21), ("ema_trail", 10)):
        assert nah(d[spalte].iloc[-1], glatt(c, 2 / (tage + 1))[-1], 1e-9), spalte
    assert nah(d["sma_trend"].iloc[-1], sum(c[-50:]) / 50, 1e-9) and d["sma_trend"].isna().sum() == 49
    assert d["atr"].isna().sum() == 13 and nah(d["atr"].iloc[-1], atr(roh, 14).iloc[-1], 0) and nah(d["rsi"].iloc[-1], rsi(d["close"], 14).iloc[-1], 0)
    spannen = [(h - t) / s * 100 for h, t, s in zip(roh["high"], roh["low"], c)]
    assert nah(d["adr_pct"].iloc[-1], sum(spannen[-20:]) / 20, 1e-9) and d["adr_pct"].isna().sum() == 9
    assert nah(d["ret_lb"].iloc[-1], c[letzter] / c[letzter - 63] - 1, 1e-12) and d["ret_lb"].isna().sum() == 63


if __name__ == "__main__":
    alle(globals(), "Einstiegsregeln")
