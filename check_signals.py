"""
Diagnose: prueft fuer jedes Watchlist-Symbol den GESAMTEN heutigen Handelstag
gegen die Strategie-Bedingungen (nicht nur die letzten paar Kerzen).
Aufruf im Terminal (im Projektordner, venv aktiv): python check_signals.py
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import load_settings, load_watchlist
from app.indicators import add_all_indicators
from app.market_data import fetch_candles


def main():
    settings = load_settings()
    watchlist = load_watchlist()

    print(f"Timeframe={settings['timeframe']} | rsi_buy_min={settings['rsi_buy_min']} | "
          f"rsi_buy_max={settings['rsi_buy_max']} | volume_spike_factor={settings['volume_spike_factor']}\n")

    today_ny = datetime.now(ZoneInfo("America/New_York")).date()

    for entry in watchlist:
        yf_sym = entry["yf_symbol"]
        print(f"===== {yf_sym} =====")
        try:
            df = fetch_candles(yf_sym, settings["timeframe"], settings.get("lookback_period"))
        except Exception as exc:
            print("  FEHLER beim Laden:", exc)
            continue
        df = add_all_indicators(df, settings)
        if len(df) < 2:
            print("  Zu wenig Kerzen.")
            continue

        # Nur die Kerzen des heutigen Handelstags (NY-Zeit)
        df_today = df[df.index.tz_convert("America/New_York").date == today_ny]
        if df_today.empty:
            print("  Keine Kerzen fuer heute gefunden (Markt evtl. noch nicht offen/schon zu).")
            continue

        n_bars = len(df_today)
        crosses = 0
        would_buys = 0
        rsi_ok_bars = 0
        prev_row = None
        for ts, row in df_today.iterrows():
            if prev_row is not None:
                bullish_cross = prev_row["ema_fast"] <= prev_row["ema_slow"] and row["ema_fast"] > row["ema_slow"]
                rsi_ok = settings["rsi_buy_min"] <= row["rsi"] <= settings["rsi_buy_max"]
                macd_ok = row["macd_hist"] > 0
                volume_ok = bool(row["volume_spike"])
                if rsi_ok:
                    rsi_ok_bars += 1
                if bullish_cross:
                    crosses += 1
                    would_buy = rsi_ok and (macd_ok or volume_ok)
                    tag = " -> WAERE BUY GEWESEN" if would_buy else " (RSI/MACD/Volumen nicht erfuellt)"
                    print(f"  EMA-Cross um {ts}: close={row['close']:.2f} rsi={row['rsi']:.1f} "
                          f"macd_hist={row['macd_hist']:.4f} vol_spike={volume_ok}{tag}")
                    if would_buy:
                        would_buys += 1
            prev_row = row

        last = df_today.iloc[-1]
        print(f"  Heute insgesamt: {n_bars} Kerzen geprueft, {crosses} EMA-Bullish-Crossover, "
              f"{would_buys} davon waeren BUY-Signale gewesen.")
        print(f"  Letzter Stand ({df_today.index[-1]}): close={last['close']:.2f} rsi={last['rsi']:.1f} "
              f"ema_fast={last['ema_fast']:.2f} ema_slow={last['ema_slow']:.2f}")
        print()


if __name__ == "__main__":
    main()
