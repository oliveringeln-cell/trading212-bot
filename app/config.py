"""
Zentrale Konfiguration des Bots.

Werte kommen aus Umgebungsvariablen / der .env-Datei (siehe .env.example).
Zusätzlich werden veränderliche Laufzeit-Einstellungen (Risiko, Watchlist)
in JSON-Dateien im Projektverzeichnis persistiert, damit sie über das
Dashboard geändert werden können, ohne den Prozess neu zu starten.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# Einstellungen liegen in zwei Dateien (seit 2026-12-12):
#   settings.json        gemeinsame Werte, im Repo. Wird vom Programm nie beschrieben.
#   settings.local.json  nur die Abweichungen dieses Rechners, NICHT im Repo (.gitignore).
#                        Das Dashboard speichert nur hierhin.
# Wirksam ist: DEFAULT_SETTINGS (unten) <- settings.json <- settings.local.json
# (rechts gewinnt). Fehlt settings.local.json, gilt settings.json wie frueher.
SETTINGS_FILE = BASE_DIR / "settings.json"
LOCAL_SETTINGS_FILE = BASE_DIR / "settings.local.json"
WATCHLIST_FILE = BASE_DIR / "watchlist.json"
JOURNAL_DB_FILE = DATA_DIR / "journal.db"


class EnvSettings(BaseSettings):
    """Statische Konfiguration aus der .env-Datei / Umgebung."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    t212_api_key: str = Field(default="", alias="T212_API_KEY")
    t212_api_secret: str = Field(default="", alias="T212_API_SECRET")
    t212_environment: str = Field(default="practice", alias="T212_ENVIRONMENT")  # "practice" | "live"
    enable_live_trading: bool = Field(default=False, alias="ENABLE_LIVE_TRADING")

    dashboard_host: str = Field(default="127.0.0.1", alias="DASHBOARD_HOST")
    dashboard_port: int = Field(default=8000, alias="DASHBOARD_PORT")
    dashboard_username: str = Field(default="", alias="DASHBOARD_USERNAME")
    dashboard_password: str = Field(default="", alias="DASHBOARD_PASSWORD")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Optional: Twelve Data (Basic, kostenlos) fuer US-Echtzeitkurse. Leer = nur Yahoo.
    twelvedata_api_key: str = Field(default="", alias="TWELVEDATA_API_KEY")

    @property
    def is_live(self) -> bool:
        """Nur 'true', wenn BEIDE Sicherheitsschalter explizit gesetzt sind."""
        return self.t212_environment.lower() == "live" and self.enable_live_trading

    @property
    def t212_base_url(self) -> str:
        # Nur wenn BEIDE Sicherheitsschalter (T212_ENVIRONMENT=live UND
        # ENABLE_LIVE_TRADING=true) gesetzt sind, wird der Live-Endpunkt verwendet.
        # Das verhindert, dass ein versehentlich falsch gesetzter Schalter allein
        # bereits echtes Geld gefährdet.
        if self.is_live:
            return "https://live.trading212.com/api/v0"
        return "https://demo.trading212.com/api/v0"


# ---------------------------------------------------------------------------
# Veränderliche Laufzeit-Einstellungen (über Dashboard editierbar)
# ---------------------------------------------------------------------------

DEFAULT_SETTINGS = {
    # Bot / Strategie
    "timeframe": "5m",              # "1m", "5m", "15m"
    "poll_interval_seconds": 60,    # wie oft neue Kerzen geprüft werden
    "lookback_period": "5d",        # yfinance-Zeitraum für Indikatorberechnung

    # Strategie-Parameter (EMA/RSI/MACD/Volumen)
    "ema_fast": 9,
    "ema_slow": 21,
    "rsi_period": 14,
    "rsi_buy_min": 45,
    "rsi_buy_max": 70,
    "rsi_exit_overbought": 78,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "volume_spike_factor": 1.3,     # Volumen muss X-fach über dem gleitenden Durchschnitt liegen
    "ema_cross_min_margin_pct": 0.05,  # Mindestabstand EMA-fast/-slow in %, sonst zaehlt es nicht als Crossover (Rauschen-Filter)
    "trend_filter_enabled": True,    # nur Long, wenn Kurs > trend_ema_period-EMA (uebergeordneter Aufwaertstrend)
    "trend_ema_period": 100,         # Periode der langfristigen Trend-EMA
    "market_structure_enabled": True,  # nur Long, wenn die letzten beiden bestaetigten Pivot-Tiefs ein hoeheres Tief bilden
    "market_structure_pivot_window": 2,  # Balken links/rechts, die ein Pivot-Tief bestaetigen muessen
    "market_structure_lookback": 40,     # wie viele Balken zurueck nach Pivot-Tiefs gesucht wird

    # Risikomanagement
    "risk_per_trade_pct": 1.0,      # % des Gesamtkapitals, das pro Trade riskiert wird
    "max_open_positions": 3,
    "stop_loss_mode": "atr",        # "atr" oder "fixed_pct"
    "atr_period": 14,
    "atr_multiplier_sl": 2.0,
    "atr_multiplier_tp": 3.0,
    "fixed_sl_pct": 1.0,
    "fixed_tp_pct": 2.0,
    "daily_drawdown_limit_pct": 3.0,  # Bot stoppt für den Tag bei -X% des Tagesstart-Eigenkapitals
    "flatten_minutes_before_close": 15,  # alle Bot-Positionen X Min. vor Börsenschluss schließen
    "trailing_stop_enabled": True,   # zieht den Stop-Loss nach, wenn der Kurs sich zu unseren Gunsten bewegt
    "breakeven_trigger_r": 1.0,       # ab X-fachem initialem Risiko im Plus wird der Stop auf Breakeven+ gezogen
    "breakeven_buffer_pct": 0.15,     # Puffer ueber dem Einstiegspreis beim Breakeven-Stop (deckt geschaetzte Kosten)
    "entry_mode": "trend_follow",     # "trend_follow" = Einstieg im bestehenden Aufwaertstrend (haeufiger) | "crossover" = nur exakter EMA-Cross in der letzten Kerze (selten)
    "entry_cross_lookback_bars": 6,   # trend_follow: Cross darf bis zu N Kerzen zurueckliegen (sonst Wiedereinstieg ueber EMA-fast nach Ruecksetzer)
    "entry_require_volume_spike": False,  # trend_follow: Volumen-Spike Pflicht? (False = nur MACD/RSI/Trend/Struktur noetig)
    "structure_stop_enabled": True,   # Stop unter dem letzten Pivot-Tief statt reinem ATR-Faktor (nur beim Einstieg; Trailing bleibt ATR-basiert)
    "structure_stop_buffer_atr": 0.5, # Puffer unter dem Pivot-Tief in ATR
    "structure_stop_min_atr": 2.0,    # Stopabstand mindestens so viele ATR (nicht im Rauschen)
    "structure_stop_max_atr": 4.0,    # Stopabstand hoechstens so viele ATR (nicht absurd weit)
    "structure_target_rr": 2.0,       # Take-Profit = rr x tatsaechlicher Stopabstand (echtes 1:rr je Trade)
    "macd_exit_requires_trend_break": True,  # MACD-Ausstieg nur, wenn der Kurs auch unter der langsamen EMA liegt (Ruecksetzer nicht verkaufen)
    "reclaim_entry_min_rsi": 58.0,    # fast-EMA-Rueckeroberung nur ab diesem RSI (frischer Cross ist davon ausgenommen)
    "adx_filter_enabled": True,       # Seitwaertsmarkt-Filter: Einstieg nur bei ADX >= adx_min
    "adx_min": 20.0,
    "adx_period": 14,
    "max_data_age_minutes": 30,       # Letzte Kerze aelter als X Min. = Boerse zu/Daten veraltet -> kein Handel, keine Orders (0 = aus)
    "entry_retry_cooldown_minutes": 5,  # Nach nicht ausgefuehrter Limit-Order: so lange kein neuer Versuch fuer diesen Ticker
    "entry_order_type": "limit",      # "limit" = Kauf mit Preisobergrenze (kein Aufschlag-Nachlaufen) | "market" = Marktorder
    "entry_limit_buffer_pct": 0.15,   # Limit-Kauf: maximal so viel % ueber dem Signalpreis
    "entry_fill_timeout_seconds": 20, # Limit-Kauf: so lange auf Ausfuehrung warten, sonst Order stornieren (kein Einstieg)
    "allowed_markets": ["EU", "US"],  # Maerkte, in denen NEUE Einstiege erlaubt sind (z.B. ["EU"] = keine FX-Gebuehr)

    # --- Strategie-Modus ---------------------------------------------------------------
    # "swing"    = Tages-Swing: Pullback im Aufwaertstrend auf TAGESKERZEN (neu, siehe app/strategy/swing_pullback.py)
    # "intraday" = bisherige 5-Minuten-Strategie (EMA/RSI/MACD)
    # "etf"      = ETF-Anteil einmal am Tag auf das Ziel einer Taktik stellen (siehe app/etf_modus.py)
    "strategy_mode": "swing",
    "swing_allowed_markets": ["US"],           # eigener Schalter (unabhaengig von allowed_markets der Intraday-Strategie). Nur US: Dilara 2026-11-24
    "swing_index_symbols": {"EU": "^GDAXI", "US": "^GSPC"},  # Marktfilter-Index je Markt (Yahoo-Symbol)
    "swing_market_filter_enabled": True,       # nur kaufen, wenn der Index ueber seiner steigenden SMA liegt
    "swing_index_sma": 50,
    "swing_ema_fast": 9,
    "swing_ema_mid": 21,
    "swing_trail_ema": 10,                     # Ausstieg bei Tagesschluss unter dieser EMA
    "swing_sma_trend": 50,
    "swing_rs_lookback_days": 63,              # Relative Staerke: Rendite ueber ca. 3 Monate
    "swing_rs_top_pct": 40.0,                  # nur das staerkste X % des Universums (je Markt)
    "swing_min_adr_pct": 1.5,                  # mittlere Tagesspanne mindestens X %
    "swing_min_adr_pct_by_market": {"US": 3.0},  # strengere ADR-Grenze je Markt (EU bleibt bei swing_min_adr_pct)
    "swing_broker_stop_enabled": True,         # Stop-Order bei Trading212 (GTC) zusaetzlich zum Software-Stop (wie settings.json)
    "swing_broker_stop_offset_pct": 0.3,       # Broker-Stop liegt x % unter dem Software-Stop
    "equity_kill_pct": 10.0,                   # Dilara 2026-12-07. Not-Aus: Eigenkapital faellt um x % unter sein Hoch -> keine neuen Einstiege bis manuelle Freigabe (0 = aus)
    "twelvedata_daily_budget": 700,            # max. Twelve-Data-Abrufe pro Tag (Gratis-Limit 800); danach nur Yahoo
    "twelvedata_max_per_minute": 7,            # Gratis-Limit 8/Min
    "swing_earnings_filter_enabled": True,     # kein Einstieg kurz vor Quartalszahlen (Termine von Yahoo, nicht immer vollstaendig)
    "swing_earnings_block_days": 3,            # Zahlen innerhalb der naechsten X Kalendertage -> kein Einstieg / Warnung bei offenen Positionen
    "swing_rsi_min": 40.0,
    "swing_rsi_max": 72.0,
    "swing_pullback_bars": 5,                  # Ruecksetzer innerhalb der letzten N Tageskerzen
    "swing_pullback_tol_atr": 0.5,             # Tief darf bis zu X ATR ueber der EMA9 bleiben und zaehlt als Beruehrung
    "swing_pullback_min_depth_atr": 0.8,       # Mindesttiefe des Ruecksetzers (Hoch der letzten 15 Tage bis Tief)
    "swing_trigger_buffer_pct": 0.05,          # Ausbruch = Hoch der Signalkerze + X %
    "swing_max_chase_atr": 0.5,                # nicht kaufen, wenn der Kurs schon > X ATR ueber dem Trigger liegt
    "swing_min_stop_atr": 0.7,
    "swing_max_stop_atr": 2.5,                 # Stop weiter weg = kein Trade
    "swing_stop_buffer_atr": 0.1,
    "swing_min_stop_fee_ratio": 5.0,           # Stopabstand in % muss mind. X-fach die Rundtrip-Gebuehr sein
    "swing_risk_per_trade_pct": 0.75,          # Dilara 2026-12-07
    "swing_max_open_positions": 1,             # Dilara 2026-11-24
    "swing_max_position_pct": 40.0,            # eine Position hoechstens X % vom Eigenkapital
    "swing_min_order_value": 2.0,              # Mindest-Ordergroesse in Kontowaehrung
    "swing_breakeven_r": 1.0,                  # ab X R im Plus: Stop auf Einstieg + Puffer
    "swing_breakeven_buffer_pct": 0.2,
    "swing_trail_atr": 3.0,                    # Chandelier: Stop folgt dem Hoch im Abstand X x Tages-ATR (nur nach oben)
    "swing_tp_r_cap": 8.0,                     # Sicherheitsziel bei X R (sonst laufen Gewinner bis Stop/Trend-Exit)
    "swing_entry_delay_min": 30,               # erst X Min. nach Handelsbeginn einsteigen
    "swing_entry_end_before_close_min": 30,    # in den letzten X Min. vor Handelsschluss nicht mehr einsteigen
    "swing_max_intraday_age_min": 35,          # Kurs fuer den Ausbruch darf hoechstens so alt sein (Yahoo Xetra ca. 15 Min.)
    "swing_entry_limit_buffer_pct": 0.3,       # Limit-Kauf: max. X % ueber dem aktuellen Kurs
    "swing_retry_cooldown_minutes": 30,        # nach nicht gefuellter Order: so lange keine neue Order fuer den Ticker
    "swing_reentry_cooldown_days": 3,          # nach einem Trade im Ticker: so viele Tage keine neue Position
    "swing_scan_batch": 8,                     # Tagesdaten: so viele Symbole pro Zyklus laden (haelt den Loop schnell)
    "swing_max_trigger_checks": 6,             # Intraday-Kurse: so viele Kandidaten pro Zyklus pruefen
    "swing_daily_period": "1y",

    # --- ETF-Modus (nur bei strategy_mode = "etf", siehe app/etf_modus.py) -----------------
    "etf_taktik": "h1_bremse",                 # welche Taktik aus app/strategy/etf_ziel.py
    "etf_einsatz_pct": 50.0,                   # hoechstens X % des Bot-Kapitals im ETF (100 = voll, kein Hebel moeglich)
    "etf_ticker": {"SXRV.DE": "SXRVd_EQ"},     # Yahoo-Symbol -> Trading-212-Ticker (vor dem Start pruefen: check_tickers.py)
    "etf_handel_von": "09:15",                 # Handelsfenster an Xetra, deutsche Zeit
    "etf_handel_bis": "17:00",                 # an kurzen Boersentagen hoert der Bot 30 Minuten vor Schluss auf
    "etf_echtgeld": False,                     # true = der ETF-Modus darf auch mit echtem Geld handeln. Nur auf Dilaras Wort.

    # Kosten (Trading212-Gebühren)
    "fx_fee_pct": 0.15,              # Trading212-FX-Gebühr in % pro Trade-Bein bei Fremdwährungs-
                                      # Instrumenten (z.B. USD-Aktie bei EUR-Konto) - faellt beim Kauf
                                      # UND beim Verkauf an, siehe Trading212Client.is_fx_trade()
    "fee_safety_multiplier": 3.0,    # Take-Profit muss mind. X-fach so groß sein wie die geschätzten
                                      # Rundtrip-Kosten (FX-Gebühr x2), sonst kein Einstieg - verhindert
                                      # Trades, die strukturell nie profitabel werden können
    "cash_safety_buffer_pct": 1.0,   # Reserve auf das freie Cash bei der Positionsgrößen-Berechnung
                                      # (z.B. 1.0 = nur 99% des freien Cash verplanen). Verhindert den
                                      # Trading212-Fehler 'insufficient-free-for-stocks-buy', wenn der
                                      # tatsächliche Ausführungspreis minimal über dem zuletzt
                                      # abgerufenen Kurs liegt (Spread/kurze Kursbewegung).

    # Zuverlässigkeit
    "market_data_timeout_seconds": 20,  # harter Timeout für den yfinance-Kursabruf (siehe market_data.py)

    # Benachrichtigungen (nur macOS – auf anderen Systemen automatisch wirkungslos)
    "desktop_notifications_enabled": True,
    "tagesbericht_enabled": False,   # einmal am Handelstag "Bot lebt" (ETF 17:45, Swing 22:15), siehe app/tagesbericht.py

    # Bot-Status
    "auto_start": False,
}

DEFAULT_WATCHLIST = [
    {"yf_symbol": "AAPL", "t212_ticker": "AAPL_US_EQ", "name": "Apple Inc."},
    {"yf_symbol": "MSFT", "t212_ticker": "MSFT_US_EQ", "name": "Microsoft Corp."},
]


def load_json(path: Path, default):
    if not path.exists():
        save_json(path, default)
        return json.loads(json.dumps(default))  # deep copy
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data) -> None:
    # Atomar schreiben (erst in Temp-Datei, dann umbenennen), damit ein
    # gleichzeitiger Lesezugriff aus dem Bot-Loop nie eine unvollstaendige
    # Datei zu Gesicht bekommt (sonst: JSONDecodeError -> Absturz des Threads).
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    tmp_path.replace(path)


def _read_settings_file(path: Path) -> dict:
    """Liest eine Einstellungs-Datei. Fehlt sie, kommt {} zurueck.
    Kaputtes JSON fuehrt bewusst zu einem Fehler (wie frueher), statt still
    auf andere Werte zurueckzufallen."""
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} muss ein JSON-Objekt sein")
    return data


def load_shared_settings(shared_file: Optional[Path] = None) -> dict:
    """Code-Standardwerte, ueberschrieben durch die gemeinsame settings.json.
    Das ist die Basis, gegen die die lokalen Abweichungen gerechnet werden."""
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    settings.update(_read_settings_file(shared_file or SETTINGS_FILE))
    return settings


def load_settings(shared_file: Optional[Path] = None, local_file: Optional[Path] = None) -> dict:
    """Wirksame Einstellungen: Standard <- settings.json <- settings.local.json.

    Schreibt nichts. Frueher wurden fehlende Schluessel in settings.json
    nachgetragen; das hat die versionierte Datei veraendert und git pull
    blockiert. Fehlende Schluessel kommen jetzt nur im Speicher aus
    DEFAULT_SETTINGS dazu, die Werte sind dieselben."""
    settings = load_shared_settings(shared_file)
    settings.update(_read_settings_file(local_file or LOCAL_SETTINGS_FILE))
    return settings


def local_differences(settings: dict, shared_file: Optional[Path] = None) -> dict:
    """Nur die Werte, die von Standard + settings.json abweichen."""
    base = load_shared_settings(shared_file)
    return {k: v for k, v in settings.items() if k not in base or base[k] != v}


def save_settings(settings: dict, shared_file: Optional[Path] = None,
                  local_file: Optional[Path] = None) -> None:
    """Speichert Dashboard-Aenderungen NUR in settings.local.json.

    Bekommt die kompletten wirksamen Einstellungen und schreibt davon nur die
    Abweichungen von settings.json. settings.json selbst bleibt unberuehrt,
    damit git pull nie an einer lokalen Aenderung scheitert."""
    save_json(local_file or LOCAL_SETTINGS_FILE, local_differences(settings, shared_file))


def load_watchlist() -> list:
    return load_json(WATCHLIST_FILE, DEFAULT_WATCHLIST)


def save_watchlist(watchlist: list) -> None:
    save_json(WATCHLIST_FILE, watchlist)


env_settings = EnvSettings()
