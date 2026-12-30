from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, model_validator


class SettingsUpdate(BaseModel):
    """Alle Felder optional -> Teil-Updates über PATCH-artiges POST möglich."""
    timeframe: Optional[str] = None
    poll_interval_seconds: Optional[int] = None
    lookback_period: Optional[str] = None

    ema_fast: Optional[int] = None
    ema_slow: Optional[int] = None
    rsi_period: Optional[int] = None
    rsi_buy_min: Optional[float] = None
    rsi_buy_max: Optional[float] = None
    rsi_exit_overbought: Optional[float] = None
    macd_fast: Optional[int] = None
    macd_slow: Optional[int] = None
    macd_signal: Optional[int] = None
    volume_spike_factor: Optional[float] = None
    ema_cross_min_margin_pct: Optional[float] = None
    trend_filter_enabled: Optional[bool] = None
    trend_ema_period: Optional[int] = None
    market_structure_enabled: Optional[bool] = None
    market_structure_pivot_window: Optional[int] = None
    market_structure_lookback: Optional[int] = None

    risk_per_trade_pct: Optional[float] = None
    max_open_positions: Optional[int] = None
    stop_loss_mode: Optional[str] = None
    atr_period: Optional[int] = None
    atr_multiplier_sl: Optional[float] = None
    atr_multiplier_tp: Optional[float] = None
    fixed_sl_pct: Optional[float] = None
    fixed_tp_pct: Optional[float] = None
    daily_drawdown_limit_pct: Optional[float] = None
    flatten_minutes_before_close: Optional[int] = None
    trailing_stop_enabled: Optional[bool] = None
    breakeven_trigger_r: Optional[float] = None
    breakeven_buffer_pct: Optional[float] = None
    entry_mode: Optional[str] = None
    entry_cross_lookback_bars: Optional[int] = None
    entry_require_volume_spike: Optional[bool] = None
    structure_stop_enabled: Optional[bool] = None
    structure_stop_buffer_atr: Optional[float] = None
    structure_stop_min_atr: Optional[float] = None
    structure_stop_max_atr: Optional[float] = None
    structure_target_rr: Optional[float] = None
    macd_exit_requires_trend_break: Optional[bool] = None
    reclaim_entry_min_rsi: Optional[float] = None
    adx_filter_enabled: Optional[bool] = None
    adx_min: Optional[float] = None
    adx_period: Optional[int] = None
    max_data_age_minutes: Optional[float] = None
    entry_retry_cooldown_minutes: Optional[float] = None
    entry_order_type: Optional[str] = None
    entry_limit_buffer_pct: Optional[float] = None
    entry_fill_timeout_seconds: Optional[int] = None
    allowed_markets: Optional[list[str]] = None
    market_data_timeout_seconds: Optional[int] = None
    desktop_notifications_enabled: Optional[bool] = None

    strategy_mode: Optional[str] = None
    swing_allowed_markets: Optional[list[str]] = None
    swing_index_symbols: Optional[dict[str, str]] = None
    swing_market_filter_enabled: Optional[bool] = None
    swing_index_sma: Optional[int] = None
    swing_ema_fast: Optional[int] = None
    swing_ema_mid: Optional[int] = None
    swing_trail_ema: Optional[int] = None
    swing_sma_trend: Optional[int] = None
    swing_rs_lookback_days: Optional[int] = None
    swing_rs_top_pct: Optional[float] = None
    swing_min_adr_pct: Optional[float] = None
    swing_min_adr_pct_by_market: Optional[dict[str, float]] = None
    swing_earnings_filter_enabled: Optional[bool] = None
    swing_earnings_block_days: Optional[int] = None
    swing_rsi_min: Optional[float] = None
    swing_rsi_max: Optional[float] = None
    swing_pullback_bars: Optional[int] = None
    swing_pullback_tol_atr: Optional[float] = None
    swing_pullback_min_depth_atr: Optional[float] = None
    swing_trigger_buffer_pct: Optional[float] = None
    swing_max_chase_atr: Optional[float] = None
    swing_min_stop_atr: Optional[float] = None
    swing_max_stop_atr: Optional[float] = None
    swing_stop_buffer_atr: Optional[float] = None
    swing_min_stop_fee_ratio: Optional[float] = None
    swing_risk_per_trade_pct: Optional[float] = None
    swing_max_open_positions: Optional[int] = None
    swing_max_position_pct: Optional[float] = None
    swing_min_order_value: Optional[float] = None
    swing_breakeven_r: Optional[float] = None
    swing_breakeven_buffer_pct: Optional[float] = None
    swing_trail_atr: Optional[float] = None
    swing_tp_r_cap: Optional[float] = None
    swing_entry_delay_min: Optional[int] = None
    swing_entry_end_before_close_min: Optional[int] = None
    swing_max_intraday_age_min: Optional[float] = None
    swing_entry_limit_buffer_pct: Optional[float] = None
    swing_retry_cooldown_minutes: Optional[float] = None
    swing_reentry_cooldown_days: Optional[float] = None
    swing_scan_batch: Optional[int] = None
    swing_max_trigger_checks: Optional[int] = None
    swing_daily_period: Optional[str] = None


WATCHLIST_MARKETS = ("US", "EU")


class WatchlistItem(BaseModel):
    """Ein Watchlist-Eintrag. Zusatzfelder bleiben erhalten (extra="allow").

    `market` fehlt oder ist leer -> wie in bot_engine._market_for aus dem Ticker
    abgeleitet (`_US_EQ` -> US, sonst EU). Frueher stand hier pauschal "EU":
    neue US-Titel landeten so als EU und wurden im Swing-Modus (nur US) still
    uebersprungen."""
    model_config = ConfigDict(extra="allow")

    yf_symbol: str
    t212_ticker: str
    name: str = ""
    market: Optional[str] = None  # "US" | "EU" (Swing-Modus filtert danach)

    @model_validator(mode="after")
    def _fill_market(self) -> "WatchlistItem":
        market = (self.market or "").strip().upper()
        if not market:
            market = "US" if "_US_EQ" in self.t212_ticker else "EU"
        if market not in WATCHLIST_MARKETS:
            raise ValueError(f"market muss US oder EU sein, nicht {self.market!r}")
        self.market = market
        return self


class KillSwitchRequest(BaseModel):
    liquidate_all: bool = False
