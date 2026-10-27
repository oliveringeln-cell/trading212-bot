"""
Technische Indikatoren – reine pandas/numpy-Implementierungen (keine TA-Lib-Abhängigkeit,
damit die Installation überall unkompliziert funktioniert).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi_values = 100 - (100 / (1 + rs))
    return rsi_values.fillna(50.0)


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, signal)
    histogram = macd_line - signal_line
    return pd.DataFrame({"macd": macd_line, "signal": signal_line, "hist": histogram})


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        (high - low),
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average Directional Index (Wilder): Trendstaerke. Unter ~20 = Seitwaertsmarkt ohne klaren Trend."""
    high, low, close = df["high"], df["low"], df["close"]
    up, down = high.diff(), -low.diff()
    plus_dm = ((up > down) & (up > 0)) * up
    minus_dm = ((down > up) & (down > 0)) * down
    tr = pd.concat([(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
    alpha = 1 / period
    atr_w = tr.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    plus_di = 100 * plus_dm.ewm(alpha=alpha, min_periods=period, adjust=False).mean() / atr_w
    minus_di = 100 * minus_dm.ewm(alpha=alpha, min_periods=period, adjust=False).mean() / atr_w
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, float("nan"))
    return dx.ewm(alpha=alpha, min_periods=period, adjust=False).mean()


def volume_spike(df: pd.DataFrame, lookback: int = 20, factor: float = 1.5) -> pd.Series:
    """True, wenn das aktuelle Volumen mind. `factor`-mal über dem gleitenden Durchschnitt liegt."""
    avg_vol = df["volume"].rolling(lookback, min_periods=max(5, lookback // 2)).mean()
    return df["volume"] > (avg_vol * factor)


def find_swing_lows(df: pd.DataFrame, pivot_window: int = 2) -> list[tuple[int, float]]:
    """Findet bestätigte Pivot-Tiefs ("Fractal Lows"): ein Balken, dessen Low echt niedriger
    ist als das Low aller `pivot_window` Balken davor UND danach. Gibt eine Liste von
    (Positions-Index im df, Low-Wert) in chronologischer Reihenfolge zurück. Die letzten
    `pivot_window` Balken können naturgemäß noch nicht bestätigt sein (Pivot braucht
    Balken danach zur Bestätigung -> etwas Lag, das ist bei Marktstruktur-Erkennung normal)."""
    lows = df["low"].to_numpy()
    n = len(lows)
    swings: list[tuple[int, float]] = []
    for i in range(pivot_window, n - pivot_window):
        window = lows[i - pivot_window:i + pivot_window + 1]
        is_lowest = lows[i] == window.min()
        is_unique = (window == window.min()).sum() == 1
        if is_lowest and is_unique:
            swings.append((i, float(lows[i])))
    return swings


def bullish_market_structure(df: pd.DataFrame, pivot_window: int = 2, lookback: int = 40) -> tuple[bool, str]:
    """Prüft, ob die letzten beiden bestätigten Pivot-Tiefs innerhalb der letzten `lookback`
    Balken eine Aufwärtsstruktur bilden (höheres Tief über dem vorherigen) - siehe
    "Higher low above EMA for buys" aus dem recherchierten Setup. Nur für Long-Einstiege
    relevant (Invest-Konto erlaubt ohnehin keine Leerverkäufe)."""
    recent = df.iloc[-lookback:] if len(df) > lookback else df
    recent = recent.reset_index(drop=True)
    swings = find_swing_lows(recent, pivot_window)
    if len(swings) < 2:
        return False, "Nicht genug bestätigte Pivot-Tiefs für Marktstruktur-Check"
    (_, low_prev), (_, low_last) = swings[-2], swings[-1]
    if low_last > low_prev:
        return True, f"Höheres Tief bestätigt ({low_prev:.4f} -> {low_last:.4f})"
    return False, f"Kein höheres Tief ({low_prev:.4f} -> {low_last:.4f})"


def last_swing_low(df: pd.DataFrame, pivot_window: int = 2, lookback: int = 40) -> float | None:
    """Low des juengsten bestaetigten Pivot-Tiefs innerhalb der letzten `lookback` Balken
    (None, wenn keines gefunden). Dient als struktureller Stop-Loss-Anker: faellt der Kurs
    darunter, ist das hoehere Tief gebrochen und die Einstiegsidee ungueltig."""
    recent = df.iloc[-lookback:] if len(df) > lookback else df
    swings = find_swing_lows(recent.reset_index(drop=True), pivot_window)
    return swings[-1][1] if swings else None


def add_all_indicators(df: pd.DataFrame, settings: dict) -> pd.DataFrame:
    """Reichert einen OHLCV-DataFrame mit allen für die Strategie benötigten Spalten an."""
    out = df.copy()
    out["ema_fast"] = ema(out["close"], settings["ema_fast"])
    out["ema_slow"] = ema(out["close"], settings["ema_slow"])
    out["ema_trend"] = ema(out["close"], settings.get("trend_ema_period", 100))
    out["rsi"] = rsi(out["close"], settings["rsi_period"])

    macd_df = macd(out["close"], settings["macd_fast"], settings["macd_slow"], settings["macd_signal"])
    out["macd"] = macd_df["macd"]
    out["macd_signal"] = macd_df["signal"]
    out["macd_hist"] = macd_df["hist"]

    out["atr"] = atr(out, settings["atr_period"])
    out["adx"] = adx(out, int(settings.get("adx_period", 14)))
    out["volume_spike"] = volume_spike(out, factor=settings["volume_spike_factor"])

    return out


def add_swing_indicators(df: pd.DataFrame, settings: dict) -> pd.DataFrame:
    """Indikatoren fuer die Tages-Swing-Strategie (Eingabe: TAGESKERZEN, nur abgeschlossene)."""
    out = df.copy()
    c = out["close"]
    sma_n = int(settings.get("swing_sma_trend", 50))
    out["ema_f"] = ema(c, int(settings.get("swing_ema_fast", 9)))
    out["ema_m"] = ema(c, int(settings.get("swing_ema_mid", 21)))
    out["ema_trail"] = ema(c, int(settings.get("swing_trail_ema", 10)))
    out["sma_trend"] = c.rolling(sma_n, min_periods=sma_n).mean()
    out["atr"] = atr(out, 14)
    out["rsi"] = rsi(c, 14)
    # ADR: mittlere Tagesspanne in % vom Kurs (20 Tage)
    out["adr_pct"] = ((out["high"] - out["low"]) / c * 100).rolling(20, min_periods=10).mean()
    # Relative Staerke: Rendite ueber das Rang-Fenster (Standard 63 Handelstage = ca. 3 Monate)
    lb = int(settings.get("swing_rs_lookback_days", 63))
    out["ret_lb"] = c / c.shift(lb) - 1
    return out
