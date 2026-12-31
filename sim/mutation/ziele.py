"""Welche Stellen werden geprueft, und wie viel Geld haengt daran?

Je Datei eine Liste von (Bereich, Muster). Muster = "Klasse.funktion", * ist erlaubt. Die erste passende Zeile gewinnt.
AUS als Bereich nimmt eine Funktion heraus. Gibt es eine Funktion im aktuellen Code-Stand nicht, wird sie uebersprungen.
Neue Funktionen in bot_engine.py und trading212_client.py hier eintragen, sonst werden sie nicht geprueft. Die mit
[Haertung] kommen mit dem Branch oliver/bot-haertung.
"""
from __future__ import annotations

ORDER = "Order"            # senden, suchen, Sperre nach unklarem Kauf, Ausfuehrungskurs
STOP = "Stop"              # Software-Stop, Stop im Markt
GROESSE = "Größe"          # Stueckzahl, Wechselkurs, Gebuehren-Check
NOTAUS = "Not-Aus"         # Kill-Switch, Tagesverlust, Liquidation
JOURNAL = "Journal"        # Gewinn/Verlust, Abgleich mit dem Broker
EINSTIEG = "Einstieg"      # Einstiegsregeln, Indikatoren, Handelszeiten
REST = "Rest"              # Auswertung, Anzeige
SIMULATION = "Simulation"  # Rechenkern der Papier-Simulation
AUS = ""

REIHENFOLGE = [ORDER, STOP, GROESSE, NOTAUS, JOURNAL, EINSTIEG, REST, SIMULATION]   # nach Geld-Risiko
ZIEL_PROZENT = {ORDER: 90, STOP: 90, GROESSE: 90, NOTAUS: 90}                       # so viel soll erwischt werden
ZIEL_SONST = 75

ZIELE: dict[str, list[tuple[str, str]]] = {
    "app/trading212_client.py": [
        (ORDER, "Trading212Client._request"),
        (ORDER, "Trading212Client.place_*"),
        (ORDER, "Trading212Client._place_order"),
        (ORDER, "Trading212Client._order_*"),
        (ORDER, "Trading212Client._find_sent_order"),
        (ORDER, "Trading212Client.cancel_order"),
        (ORDER, "Trading212Client.get_open_orders"),
        (ORDER, "Trading212Client.get_order_history"),
        (ORDER, "_parse_time"),
        (ORDER, "order_ausgang"),          # [Haertung]
        (ORDER, "orders_laut_historie"),
        (ORDER, "_historie"),
        (ORDER, "_angelegt"),              # [Haertung]
        (ORDER, "zahl"),                   # [Haertung]
        (ORDER, "von_mensch"),
        (ORDER, "HISTORIE_ANZAHL"),
        (GROESSE, "_abrunden"),
        (ORDER, "Trading212Client.*"),
        (ORDER, "Trading212Client.ORDER_CHECK_WAIT_S"),
        (ORDER, "Trading212Client.ORDER_MATCH_WINDOW_S"),
    ],
    "app/broker_stop.py": [
        (STOP, "BrokerStopGuard.*"),
    ],
    "app/risk_manager.py": [
        (GROESSE, "round_quantity_to_step"),
        (GROESSE, "RiskManager.calculate_swing_position_size"),
        (NOTAUS, "RiskManager.__init__"),
        (NOTAUS, "RiskManager.register_equity_snapshot"),
        (NOTAUS, "RiskManager.check_daily_drawdown"),
        (NOTAUS, "RiskManager.daily_limit_hit"),
        (NOTAUS, "RiskManager.equity_at_day_start"),
        (NOTAUS, "RiskManager._tagesstart_speichern"),     # [Haertung]
        (NOTAUS, "_heute"),                                # [Haertung]
        (AUS, "*"),        # compute_*, calculate_position_size: nur alter Intraday-Modus
    ],
    "app/journal.py": [
        (JOURNAL, "Journal.log_*"),
        (JOURNAL, "Journal.update_*"),
        (JOURNAL, "Journal.get_open_trade_for_ticker"),
        (JOURNAL, "Journal.get_all_open_trades"),
        (JOURNAL, "Journal.get_last_exit_time"),
        (JOURNAL, "Journal.get_today_realized_pnl"),
        (JOURNAL, "Journal.scale_trade"),
        (REST, "Journal.*"),
    ],
    "app/strategy/swing_pullback.py": [
        (REST, "SwingPullbackStrategy.generate_signal"),   # im Swing-Modus nicht genutzt, nur Schnittstelle
        (EINSTIEG, "*"),
    ],
    "app/indicators.py": [
        (EINSTIEG, "ema"),
        (EINSTIEG, "rsi"),
        (EINSTIEG, "atr"),
        (EINSTIEG, "add_swing_indicators"),
        (AUS, "*"),        # Rest nur alter Intraday-Modus
    ],
    "app/bot_engine.py": [
        (NOTAUS, "BotEngine._equity_kill_halt"),
        (NOTAUS, "BotEngine._equity_guard_lesen"),         # [Haertung]
        (NOTAUS, "BotEngine._tick"),
        (STOP, "BotEngine._tick_ohne_kontostand"),
        (STOP, "BotEngine._swing_offene_verwalten"),
        (NOTAUS, "BotEngine.kill"),
        (NOTAUS, "BotEngine._kill_*"),
        (NOTAUS, "BotEngine._bot_stuecke_ohne_journal"),
        (NOTAUS, "BotEngine.herunterfahren"),
        (NOTAUS, "BotEngine._noch_unterwegs"),
        (NOTAUS, "BotEngine._KILL_WARTEZEIT_S"),
        (NOTAUS, "BotEngine._konto_passt"),
        (NOTAUS, "BotEngine._konto_lesen"),
        (NOTAUS, "BotEngine._konto_schreiben"),
        (NOTAUS, "BotEngine._uhr_falsch"),
        (NOTAUS, "UHR_FALSCH_AB_S"),
        (NOTAUS, "BotEngine.start"),
        (NOTAUS, "BotEngine.pause"),
        (NOTAUS, "BotEngine.resume"),
        (NOTAUS, "BotEngine.is_running"),
        (NOTAUS, "BotEngine._schalter_*"),
        (NOTAUS, "BotEngine._letzter_schalter"),
        (NOTAUS, "BotEngine._run_loop"),
        (NOTAUS, "BotEngine._einstellungen"),
        (NOTAUS, "BotEngine._watchlist_lesen"),
        (ORDER, "BotEngine._etf_*"),
        (REST, "BotEngine._notify_selten"),
        (NOTAUS, "BotEngine._liquidate_positions"),
        (ORDER, "BotEngine._buy*"),
        (ORDER, "BotEngine._order_*"),
        (ORDER, "BotEngine._kauf*"),                       # [Haertung] bis _noch_im_depot
        (ORDER, "BotEngine._verkauf*"),
        (ORDER, "BotEngine._stand_merken"),
        (ORDER, "BotEngine._gerade_gehandelt"),
        (ORDER, "BotEngine._MINDESTWERT"),
        (ORDER, "BotEngine._FEHLT_DURCHLAEUFE"),
        (ORDER, "BotEngine._depot_frei"),
        (ORDER, "BotEngine._bestand_pruefen"),
        (ORDER, "BotEngine._unbekannter_bestand"),
        (ORDER, "BotEngine._eigene_*"),
        (ORDER, "BotEngine._ausgang_unklar"),
        (ORDER, "BotEngine._mensch_dabei"),
        (ORDER, "BotEngine._vermerk_erledigt"),
        (ORDER, "BotEngine._wartet_noch"),
        (ORDER, "BotEngine._abwarten"),
        (ORDER, "BotEngine._offene_verkaeufe"),
        (ORDER, "BotEngine._nur_ein_teil"),
        (ORDER, "BotEngine._ausgefuehrt"),
        (ORDER, "BotEngine._teil_*"),
        (ORDER, "BotEngine._noch_im_depot"),
        (ORDER, "BotEngine._fill_price"),
        (ORDER, "BotEngine._exit_position"),
        (ORDER, "BotEngine._sell_fill_price"),
        (ORDER, "BotEngine._extract_fill_price"),
        (STOP, "BotEngine._manage_swing_trade"),
        (STOP, "BotEngine._broker_stop_*"),
        (STOP, "BotEngine._verwaiste_stops_stornieren"),   # [Haertung]
        (STOP, "BotEngine._stop_*"),
        (GROESSE, "BotEngine._enter_swing"),
        (GROESSE, "BotEngine._fx_to_account"),
        (GROESSE, "BotEngine._round_trip_fee_pct"),
        (GROESSE, "BotEngine._rebase_target"),
        (JOURNAL, "BotEngine._close_in_journal"),
        (JOURNAL, "BotEngine._nur_teil"),
        (JOURNAL, "BotEngine._reconcile_journal"),
        (JOURNAL, "BotEngine._abgleich*"),                 # [Haertung]
        (JOURNAL, "BotEngine._journal_fx"),
        (JOURNAL, "BotEngine._handverkauf*"),
        (JOURNAL, "BotEngine._beleg_handverkauf"),
        (JOURNAL, "BotEngine._split_buchen"),
        (EINSTIEG, "BotEngine._tick_swing"),
        (EINSTIEG, "BotEngine._swing_*"),
        (EINSTIEG, "BotEngine._session_minutes"),
        (EINSTIEG, "BotEngine._td_quote"),
        (EINSTIEG, "BotEngine._market_for"),
        (EINSTIEG, "BotEngine._today_str"),
        (EINSTIEG, "BotEngine._get_swing_strategy"),
        (EINSTIEG, "_MARKET_SCHEDULES"),
        (EINSTIEG, "_TZ_CLOSE_MINUTES"),
        (REST, "BotEngine._refresh_account_state"),
        (AUS, "*"),        # Start/Pause/Schleife und alter Intraday-Modus
    ],
    "app/etf_modus.py": [
        (ORDER, "*"),
    ],
    "app/strategy/etf_ziel.py": [
        (EINSTIEG, "*"),
    ],
    "app/kalender.py": [
        (EINSTIEG, "*"),
    ],
    "app/state_file.py": [
        (JOURNAL, "*"),
    ],
    "app/market_data.py": [
        (EINSTIEG, "*"),
    ],
    "sim/etf_papier.py": [
        (SIMULATION, "*"),
    ],
    "sim/zielgewichte.py": [
        (SIMULATION, "*"),
    ],
    "sim/engine.py": [
        (SIMULATION, "*"),
    ],
    "sim/metrics.py": [
        (SIMULATION, "*"),
    ],
}

# Funktionen, die nur bis zu einer Anweisung zaehlen (danach beginnt der alte Intraday-Weg)
NUR_BIS: dict[tuple[str, str], str] = {
    ("app/bot_engine.py", "BotEngine._tick"): "watchlist = self.watchlist_getter()",
}

# Woher die Einstellungen kommen, die es immer gibt (siehe mutanten.py, Ersatzwerte)
EINSTELLUNGEN = ("app/config.py", "DEFAULT_SETTINGS")
