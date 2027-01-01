# Mutationstests: Merken unsere Tests, wenn im Bot etwas kaputtgeht?

Stand: 2027-01-01 · Oliver · Werkzeug `sim/mutation/` · Neue Tests `tests/test_bot_*.py` (PR #17, steckt in PR #30), `tests/test_etf_luecken.py`, zweite Runde `tests/test_*_luecken_2.py`, dritte `tests/test_bot_luecken_3.py` (PR #69) · **Lies auch:** `fallen.md`

## Kurz
- **Heute (ganzer Lauf, 01.01.2027):** Ein Programm baut 12.445 kleine Fehler in Kopien des Bots ein. Unsere Tests bemerken **91 %**, im Code, an dem direkt Geld hängt (Order, Stop, Größe, Not-Aus), **93 %**. Ziel sind dort 90 %. Siehe [Ganzer Lauf](#ganzer-lauf).
- **Erste Messung (27.12.2026, 3.595 Fehler):** mit den Tests von damals **36 %**, mit den neuen Tests **97 %**. Seitdem ist der Bot viel größer geworden.
- Beim Schreiben der Tests sind **23 echte Fehler im Bot** aufgefallen, 3 davon schwer. PR #19 (Bot-Härtung) und PR #26 beheben 22 davon, auch die 3 schweren. Der 23. (Nr. 17) bleibt mit Absicht: Freigegeben wird der Kill-Switch durch Löschen der Datei. Siehe [Gefundene Fehler](#gefundene-fehler-im-bot).
- **ETF-Modus (30.12.2026):** von 69 % auf **88 %**. Siehe [ETF-Modus](#etf-modus-und-nachträge-im-swing-teil).
- **Order-Code im Swing-Teil, neu gemessen nach der Härtung (30.12.2026):** von 82 % auf **91 %**. Siehe [Zweite Runde](#zweite-runde).
- **Was kein Test merkt, ist jetzt gegengelesen:** Von den Einstufungen „ändert nichts“ waren aus der ersten Runde 4 von 100 falsch, aus der zweiten 9 von 100. Dafür gibt es nun Tests. Dabei fielen zwei seltene Fehler im Bot auf (`fallen.md`, „gefunden 2026-12-30“). Eine fremde Prüfung fand am 31.12. noch einmal 26 falsche von 539 Einträgen.

## Was das ist
Das Programm ändert je Versuch genau eine Stelle: `<` statt `<=`, Plus statt Minus, eine Zeile fehlt, eine Bedingung ist umgedreht. Danach laufen unsere Tests.
- Test schlägt an: Fehler **erwischt**. Im Zweifel zählt nur das einzelne Nachrechnen am Ende: wenn die Zeit abläuft, oder wenn ein Test auf einem vollen PC auch ohne Fehler mal rot ist.
- Alle Tests bleiben grün: Fehler **überlebt**. An dieser Stelle fehlt ein Test.
- Kein Test führt die Zeile aus: **ungetestet**.

Der echte Arbeitsordner wird dabei nie verändert. Kein Netz, kein Broker, keine Schlüssel.

## Starten
| Befehl | Wirkung |
|---|---|
| `python -m sim.mutation` | alles prüfen (dauert sehr lange, siehe unten) |
| `python -m sim.mutation --datei broker_stop.py` | nur eine Datei |
| `python -m sim.mutation --funktion _buy_inner` | nur eine Funktion (ab 10 Minuten: Vorher laufen alle Tests einmal ohne Fehler) |
| `python -m sim.mutation --nur-offene` | nur nachprüfen, was beim letzten Mal offen blieb |
| `python -m sim.mutation --ausnahmen-pruefen` | auch die Ausnahmen testen (siehe unten): Bemerkt sie doch ein Test? |
| `python -m sim.mutation --liste --funktion _buy_inner` | nur zeigen, welche Fehler eingebaut würden |
| `python -m sim.mutation --vergleich vorher` | zwei gespeicherte Ergebnisse vergleichen (`--name` gibt einem Lauf seinen Namen) |

Ergebnis: Tabelle im Fenster und `data/mutation/ergebnis.md` (nicht im Repo), mit jeder überlebten Stelle vorher und nachher. Ohne Angabe laufen 12 Prozesse gleichzeitig (auf kleineren Rechnern Kerne minus 2), mit `--prozesse 28` mehr. Immer mit niedriger Priorität.

**Dauer:** Zuerst laufen alle Tests einmal ohne Fehler, das sind rund 25 Minuten Rechenzeit, geteilt durch die Zahl der Prozesse. Danach braucht jeder Fehler im Schnitt mindestens eine Minute Rechenzeit. Fehler, die kein Test bemerkt, brauchen am längsten, weil dann alle Tests laufen.
**Schneller:** zuerst ohne die großen Tests (`--ohne-tests test_etf_befunde.py --ohne-tests "test_suche*.py" --ohne-tests "test_replay*.py"`), danach mit `--nur-offene` und allen Tests nur noch prüfen, was übrig blieb. Beide Male denselben `--name` angeben.

**Wann?** Nach jeder Änderung am Order-, Stop-, Größen- oder Kill-Switch-Code für die geänderte Funktion. Den ganzen Lauf nur gelegentlich.
**Ausnahme eintragen:** Ändert ein Fehler am Verhalten nichts, kann ihn kein Test bemerken. Er kommt mit Begründung in `sim/mutation/gleichwertig.json` und zählt dann nicht mit. Ein Eintrag gilt für genau eine Stelle. Steht dieselbe Zeile mehrmals in der Funktion, sagt `nr`, welche gemeint ist (Zahl oder Liste, von oben ab 0), und `von`, wie viele es gibt. Passt ein Eintrag nicht mehr zum Code, gilt er nicht: `tests/test_mutation.py` nennt ihn, und der Fehler zählt wieder als überlebt. Rot wird der Test davon nicht, sonst müsste jeder, der im Bot eine Zeile ändert, zuerst diese Liste pflegen. Im Zweifel weglassen: Ein Fehler zu viel unter den überlebten schadet nicht, ein versteckter schon.
**Neuen Test schreiben:** `tests/bot_hilfen.py` spielt Trading 212, Yahoo und die Uhr nach. Ein Test ist damit 3 bis 10 Zeilen lang.

## Ganzer Lauf
Stand 01.01.2027, Bot auf `main` (`7865883`), alle Ziele, alle Tests von dort. Die Tests aus PR #69 sind noch nicht dabei.

| Bereich | Fehler | erwischt | überlebt | führt kein Test aus | gleichwertig |
|---|---:|---:|---:|---:|---:|
| Order senden, Kauf, Verkauf | 4.801 | **93 %** | 344 | 4 | 485 |
| Stop | 728 | **97 %** | 23 | 0 | 64 |
| Positionsgröße, Wechselkurs | 254 | **98 %** | 6 | 0 | 17 |
| Kill-Switch, Tageslimit, Not-Aus-Knopf | 990 | **90 %** | 99 | 0 | 52 |
| Journal, Abgleich mit dem Broker | 738 | **91 %** | 58 | 11 | 87 |
| Einstiegsregeln, Handelszeiten | 1.822 | **89 %** | 109 | 87 | 17 |
| Auswertung, Anzeige | 203 | **91 %** | 16 | 2 | 0 |
| Rechenkern der Papier-Simulation | 2.187 | **89 %** | 219 | 23 | 0 |
| **gesamt** | 11.723 | **91 %** | 874 | 127 | 722 |

- **Gleichwertig** heißt: Der Fehler ändert nichts, was zählt, deshalb zählt er nicht mit. Die 722 Fehler aus der Liste (495 Einträge) liefen trotzdem mit, und kein Test bemerkt einen davon. 19 weitere fielen dabei auf und sind raus.
- **Überlebt oder nie ausgeführt:** 1.001 Fehler. Bei 709 ist nur eine Zahl oder Grenze anders, zum Beispiel 601 statt 600 Sekunden oder `<` statt `<=`. Von den übrigen 292 sitzen 83 im Code, an dem direkt Geld hängt.
- **Nie ausgeführt** sind 127 davon. 71 sitzen im Abruf von Kursen und Terminen bei Yahoo und Twelve Data (`market_data.py`): Die Tests spielen ihn nach, den echten startet keiner. 16 sitzen in `is_market_likely_open`, das der Bot nicht mehr benutzt.
- **Die Liste war zum Teil falsch.** Meist stand dieselbe Zeile mehrmals in einer Funktion, und die Begründung galt nur für eine davon. Seitdem gilt ein Eintrag für genau eine Stelle. 137 Fehler sind raus: 83 bemerken die Tests längst, 10 erst die neuen aus PR #69, 44 noch keiner.
- **Wo neue Tests am meisten bringen:** Abgleich mit dem Depot (`_reconcile_journal`), Kauf ohne Antwort (`_kauf_klaeren`, `_kauf_nachrechnen`), Verkauf (`_verkaufen`, `_exit_position`), Kill-Switch nach einem Teilverkauf (`_liquidate_positions`), im ETF-Modus fehlende Stücke (`_fehlbestand`) und der Eintrag ins Journal (`_buchen`).
- **So lief er:** auf GitHub in 24 Aufgaben, jede 1 bis gut 3 Stunden mit 4 Prozessen, zusammen 52 Stunden. Die großen Testdateien waren dafür in Teile zerlegt, sonst dauert es noch länger. Skripte und jedes Einzelergebnis liegen bei Oliver (`trading212-daten/pruefungen/mutation-voller-lauf/`).

## Erste Messung
Stand 27.12.2026 (`4816c94`). „Vorher“ sind die 7 Testdateien bis PR #8, „nachher“ dieselben plus 9 neue (`test_bot_*.py`).

| Bereich | Fehler eingebaut | vorher erwischt | nachher erwischt | Ziel | noch offen |
|---|---:|---:|---:|---:|---:|
| Order senden, Kauf, Verkauf | 632 | 46 % | **98 %** | 90 % | 10 |
| Stop | 332 | 36 % | **98 %** | 90 % | 7 |
| Positionsgröße, Wechselkurs | 228 | 40 % | **99 %** | 90 % | 3 |
| Kill-Switch, Tageslimit, Not-Aus-Knopf | 168 | 11 % | **100 %** | 90 % | 0 |
| Journal, Abgleich mit dem Broker | 172 | 45 % | **94 %** | 75 % | 10 |
| Einstiegsregeln, Handelszeiten | 1160 | 33 % | **96 %** | 75 % | 45 |
| Auswertung, Anzeige | 192 | 17 % | **93 %** | 75 % | 14 |
| Rechenkern der Papier-Simulation | 711 | 39 % | **95 %** | 75 % | 34 |
| **gesamt** | 3595 | 36 % | **97 %** |  | 123 |

| Datei | Fehler eingebaut | vorher erwischt | nachher erwischt | noch offen |
|---|---:|---:|---:|---:|
| `app/trading212_client.py` | 332 | 42 % | **98 %** | 7 |
| `app/broker_stop.py` | 179 | 29 % | **97 %** | 6 |
| `app/risk_manager.py` | 126 | 46 % | **98 %** | 3 |
| `app/journal.py` | 266 | 30 % | **94 %** | 16 |
| `app/strategy/swing_pullback.py` | 295 | 36 % | **99 %** | 3 |
| `app/indicators.py` | 94 | 50 % | **100 %** | 0 |
| `app/bot_engine.py` | 1592 | 33 % | **97 %** | 54 |
| `sim/engine.py` | 389 | 53 % | **95 %** | 20 |
| `sim/metrics.py` | 322 | 23 % | **96 %** | 14 |

<details><summary>Je Funktion</summary>

| Datei | Funktion | Bereich | Fehler | vorher | nachher | offen |
|---|---|---|---:|---:|---:|---:|
| trading212_client.py | `ORDER_CHECK_WAIT_S` | Order | 4 | 0 % | 100 % |  |
| trading212_client.py | `ORDER_MATCH_WINDOW_S` | Order | 4 | 25 % | 100 % |  |
| trading212_client.py | `_request` | Order | 142 | 37 % | 96 % | 5 |
| trading212_client.py | `place_market_order` | Order | 5 | 20 % | 100 % |  |
| trading212_client.py | `place_limit_order` | Order | 9 | 11 % | 100 % |  |
| trading212_client.py | `place_stop_order` | Order | 9 | 11 % | 100 % |  |
| trading212_client.py | `_place_order` | Order | 29 | 86 % | 100 % |  |
| trading212_client.py | `_order_result` | Order | 2 | 100 % | 100 % |  |
| trading212_client.py | `_find_sent_order` | Order | 44 | 48 % | 100 % |  |
| trading212_client.py | `_order_matches` | Order | 54 | 48 % | 98 % | 1 |
| trading212_client.py | `cancel_order` | Order | 1 | 100 % | 100 % |  |
| trading212_client.py | `get_open_orders` | Order | 2 | 100 % | 100 % |  |
| trading212_client.py | `get_order_history` | Order | 15 | 13 % | 100 % |  |
| trading212_client.py | `_parse_time` | Order | 12 | 42 % | 92 % | 1 |
| broker_stop.py | `VERIFY_EVERY_S` | Stop | 4 | 0 % | 100 % |  |
| broker_stop.py | `__init__` | Stop | 7 | 71 % | 71 % | 2 |
| broker_stop.py | `_load` | Stop | 4 | 25 % | 100 % |  |
| broker_stop.py | `_save` | Stop | 2 | 50 % | 100 % |  |
| broker_stop.py | `record` | Stop | 1 | 100 % | 100 % |  |
| broker_stop.py | `forget` | Stop | 2 | 0 % | 100 % |  |
| broker_stop.py | `cancel` | Stop | 9 | 0 % | 100 % |  |
| broker_stop.py | `_verify` | Stop | 15 | 33 % | 100 % |  |
| broker_stop.py | `sync` | Stop | 97 | 24 % | 97 % | 3 |
| broker_stop.py | `_adopt_open_stop` | Stop | 38 | 42 % | 97 % | 1 |
| risk_manager.py | `round_quantity_to_step` | Größe | 30 | 60 % | 93 % | 2 |
| risk_manager.py | `__init__` | Not-Aus | 5 | 60 % | 100 % |  |
| risk_manager.py | `register_equity_snapshot` | Not-Aus | 10 | 10 % | 100 % |  |
| risk_manager.py | `check_daily_drawdown` | Not-Aus | 23 | 9 % | 100 % |  |
| risk_manager.py | `daily_limit_hit` | Not-Aus | 1 | 0 % | 100 % |  |
| risk_manager.py | `equity_at_day_start` | Not-Aus | 1 | 0 % | 100 % |  |
| risk_manager.py | `calculate_swing_position_size` | Größe | 56 | 61 % | 98 % | 1 |
| journal.py | `__init__` | Rest | 5 | 60 % | 80 % | 1 |
| journal.py | `_migrate_add_initial_stop_loss` | Rest | 5 | 60 % | 80 % | 1 |
| journal.py | `_migrate_add_measure_columns` | Rest | 5 | 80 % | 80 % | 1 |
| journal.py | `_connect` | Rest | 3 | 67 % | 67 % | 1 |
| journal.py | `log_entry` | Journal | 4 | 50 % | 100 % |  |
| journal.py | `log_exit` | Journal | 61 | 44 % | 100 % |  |
| journal.py | `update_stop_loss` | Journal | 2 | 100 % | 100 % |  |
| journal.py | `update_extremes` | Journal | 2 | 100 % | 100 % |  |
| journal.py | `get_breakdowns` | Rest | 85 | 20 % | 91 % | 8 |
| journal.py | `get_open_trade_for_ticker` | Journal | 1 | 100 % | 100 % |  |
| journal.py | `get_last_exit_time` | Journal | 10 | 70 % | 90 % | 1 |
| journal.py | `get_all_open_trades` | Journal | 1 | 100 % | 100 % |  |
| journal.py | `get_trades` | Rest | 7 | 43 % | 86 % | 1 |
| journal.py | `get_stats` | Rest | 60 | 0 % | 100 % |  |
| journal.py | `get_today_realized_pnl` | Journal | 8 | 50 % | 88 % | 1 |
| journal.py | `export_csv` | Rest | 6 | 0 % | 83 % | 1 |
| journal.py | `to_dict_list` | Rest | 1 | 100 % | 100 % |  |
| swing_pullback.py | `_f` | Einstieg | 6 | 33 % | 100 % |  |
| swing_pullback.py | `_bar_date` | Einstieg | 3 | 33 % | 100 % |  |
| swing_pullback.py | `evaluate` | Einstieg | 195 | 30 % | 99 % | 2 |
| swing_pullback.py | `check_trigger` | Einstieg | 32 | 66 % | 100 % |  |
| swing_pullback.py | `trend_exit` | Einstieg | 46 | 50 % | 98 % | 1 |
| swing_pullback.py | `generate_signal` | Rest | 13 | 0 % | 100 % |  |
| indicators.py | `ema` | Einstieg | 2 | 50 % | 100 % |  |
| indicators.py | `rsi` | Einstieg | 38 | 47 % | 100 % |  |
| indicators.py | `atr` | Einstieg | 18 | 56 % | 100 % |  |
| indicators.py | `add_swing_indicators` | Einstieg | 36 | 50 % | 100 % |  |
| bot_engine.py | `_MARKET_SCHEDULES` | Einstieg | 28 | 0 % | 100 % |  |
| bot_engine.py | `_TZ_CLOSE_MINUTES` | Einstieg | 93 | 0 % | 100 % |  |
| bot_engine.py | `kill` | Not-Aus | 6 | 0 % | 100 % |  |
| bot_engine.py | `_tick` | Not-Aus | 24 | 17 % | 100 % |  |
| bot_engine.py | `_equity_kill_halt` | Not-Aus | 67 | 13 % | 100 % |  |
| bot_engine.py | `_refresh_account_state` | Rest | 2 | 0 % | 100 % |  |
| bot_engine.py | `_buy` | Order | 9 | 78 % | 100 % |  |
| bot_engine.py | `_order_unklar_datei` | Order | 1 | 100 % | 100 % |  |
| bot_engine.py | `_order_unklar_lesen` | Order | 21 | 95 % | 100 % |  |
| bot_engine.py | `_order_status_unknown` | Order | 8 | 88 % | 100 % |  |
| bot_engine.py | `_order_unklar_sperre` | Order | 32 | 50 % | 100 % |  |
| bot_engine.py | `_buy_inner` | Order | 118 | 50 % | 100 % |  |
| bot_engine.py | `_fill_price` | Order | 16 | 0 % | 88 % | 2 |
| bot_engine.py | `_round_trip_fee_pct` | Größe | 12 | 17 % | 100 % |  |
| bot_engine.py | `_close_in_journal` | Journal | 10 | 40 % | 100 % |  |
| bot_engine.py | `_extract_fill_price` | Order | 23 | 61 % | 100 % |  |
| bot_engine.py | `_sell_fill_price` | Order | 54 | 31 % | 98 % | 1 |
| bot_engine.py | `_broker_stop_on` | Stop | 5 | 0 % | 100 % |  |
| bot_engine.py | `_broker_stop_sync` | Stop | 24 | 0 % | 100 % |  |
| bot_engine.py | `_exit_position` | Order | 18 | 39 % | 100 % |  |
| bot_engine.py | `_reconcile_journal` | Journal | 49 | 51 % | 98 % | 1 |
| bot_engine.py | `_liquidate_positions` | Not-Aus | 31 | 0 % | 100 % |  |
| bot_engine.py | `_today_str` | Einstieg | 2 | 50 % | 100 % |  |
| bot_engine.py | `_get_swing_strategy` | Einstieg | 4 | 75 % | 100 % |  |
| bot_engine.py | `_market_for` | Einstieg | 8 | 0 % | 100 % |  |
| bot_engine.py | `_session_minutes` | Einstieg | 57 | 0 % | 98 % | 1 |
| bot_engine.py | `_swing_completed_bars` | Einstieg | 53 | 4 % | 98 % | 1 |
| bot_engine.py | `_swing_needs_refresh` | Einstieg | 28 | 46 % | 100 % |  |
| bot_engine.py | `_swing_attempted_today` | Einstieg | 8 | 88 % | 100 % |  |
| bot_engine.py | `_swing_refresh_daily` | Einstieg | 22 | 32 % | 95 % | 1 |
| bot_engine.py | `_swing_validate_tickers` | Einstieg | 27 | 37 % | 96 % | 1 |
| bot_engine.py | `_swing_next_earnings` | Einstieg | 17 | 53 % | 100 % |  |
| bot_engine.py | `_swing_earnings_soon` | Einstieg | 14 | 71 % | 100 % |  |
| bot_engine.py | `_swing_regime_ok` | Einstieg | 62 | 31 % | 100 % |  |
| bot_engine.py | `_swing_ranks` | Einstieg | 34 | 50 % | 100 % |  |
| bot_engine.py | `_td_quote` | Einstieg | 28 | 39 % | 100 % |  |
| bot_engine.py | `_swing_last_price` | Einstieg | 37 | 43 % | 100 % |  |
| bot_engine.py | `_fx_to_account` | Größe | 56 | 23 % | 100 % |  |
| bot_engine.py | `_journal_fx` | Journal | 24 | 8 % | 71 % | 7 |
| bot_engine.py | `_tick_swing` | Einstieg | 262 | 39 % | 85 % | 38 |
| bot_engine.py | `_enter_swing` | Größe | 74 | 32 % | 100 % |  |
| bot_engine.py | `_manage_swing_trade` | Stop | 124 | 54 % | 99 % | 1 |
| engine.py | `START_CAPITAL` | Simulation | 4 | 25 % | 100 % |  |
| engine.py | `RISK_PCT` | Simulation | 4 | 100 % | 100 % |  |
| engine.py | `MAX_POS_PCT` | Simulation | 4 | 100 % | 100 % |  |
| engine.py | `FX_FEE` | Simulation | 4 | 100 % | 100 % |  |
| engine.py | `SLIPPAGE` | Simulation | 4 | 100 % | 100 % |  |
| engine.py | `QTY_STEP` | Simulation | 4 | 100 % | 100 % |  |
| engine.py | `MIN_ORDER_EUR` | Simulation | 2 | 0 % | 100 % |  |
| engine.py | `risk_per_share` | Simulation | 18 | 100 % | 100 % |  |
| engine.py | `__init__` | Simulation | 11 | 100 % | 100 % |  |
| engine.py | `value` | Simulation | 15 | 33 % | 100 % |  |
| engine.py | `size` | Simulation | 67 | 49 % | 96 % | 3 |
| engine.py | `buy` | Simulation | 30 | 70 % | 93 % | 2 |
| engine.py | `sell` | Simulation | 88 | 32 % | 93 % | 6 |
| engine.py | `to_dict` | Simulation | 2 | 100 % | 100 % |  |
| engine.py | `from_dict` | Simulation | 6 | 83 % | 100 % |  |
| engine.py | `ds` | Simulation | 1 | 100 % | 100 % |  |
| engine.py | `__init__` | Simulation | 4 | 75 % | 100 % |  |
| engine.py | `_exit_checks` | Simulation | 30 | 53 % | 83 % | 5 |
| engine.py | `_close` | Simulation | 2 | 50 % | 100 % |  |
| engine.py | `_fill` | Simulation | 46 | 48 % | 91 % | 4 |
| engine.py | `process_day` | Simulation | 40 | 45 % | 100 % |  |
| engine.py | `to_dict` | Simulation | 1 | 0 % | 100 % |  |
| engine.py | `load` | Simulation | 2 | 0 % | 100 % |  |
| metrics.py | `GATE_PF/GATE_TRADES/GATE_DD` | Simulation | 12 | 8 % | 100 % |  |
| metrics.py | `GATE_WF_SHARE` | Simulation | 4 | 50 % | 100 % |  |
| metrics.py | `pf` | Simulation | 22 | 55 % | 91 % | 2 |
| metrics.py | `max_dd` | Simulation | 14 | 79 % | 100 % |  |
| metrics.py | `summarize` | Simulation | 134 | 16 % | 93 % | 9 |
| metrics.py | `gates` | Simulation | 108 | 22 % | 99 % | 1 |
| metrics.py | `fmt` | Simulation | 28 | 4 % | 93 % | 2 |

</details>

**Ausnahmen:** 88 Fehler zählten damals nicht mit, weil sie am Verhalten nichts ändern (z. B. „warte 0 Sekunden“ statt „warte nicht“), alle im Geld-Code. Zählt man sie als „überlebt“, waren es dort 93 % statt 99 %. Die Liste von heute: siehe [Ganzer Lauf](#ganzer-lauf).
**Fehlalarme:** keine. Am Ende jedes Laufs laufen die beteiligten Tests noch einmal parallel ohne eingebauten Fehler.

## ETF-Modus und Nachträge im Swing-Teil
Stand 30.12.2026. 289 weitere Abläufe: `tests/test_etf_luecken.py` (231, ETF-Modus) und `tests/test_bot_luecken.py` (58, Swing-Teil), zusammen rund 50 Sekunden.

| Stelle | Fehler vorher | erwischt | Fehler jetzt | erwischt | gleichwertig |
|---|---:|---:|---:|---:|---:|
| **ETF-Modus gesamt** | 1956 | 69 % | 2516 | **88 %** | 306 |
| Umschichten: Mengen, Reihenfolge, Handelsfenster (`_handeln`) | 119 | 71 % | 141 | **94 %** | 9 |
| Order senden (`_order`) | 78 | 82 % | 79 | **94 %** | 5 |
| Eintrag ins Journal (`_buchen`) | 122 | 66 % | 154 | **80 %** | 31 |
| Ausgang einer Order klären (`_absicht_klaeren`) | 117 | 68 % | 164 | **90 %** | 16 |
| … wenn sie nirgends zu finden ist (`_laut_bestand`) | 86 | 67 % | 99 | **88 %** | 12 |
| Vergessene Orders suchen (`_vergessene_suchen`) | 103 | 46 % | 109 | **84 %** | 17 |
| Depot und Journal vergleichen (`_bestand_pruefen`) | 92 | 71 % | 114 | **79 %** | 24 |
| Es fehlen Stücke (`_fehlbestand`) | 95 | 69 % | 117 | **91 %** | 10 |
| Es liegt mehr da als erwartet (`_mehr_da`) | – | neu | 60 | **82 %** | 11 |
| Kurs prüfen (`_kurs`) | 73 | 70 % | 75 | **84 %** | 12 |
| Kill-Switch: Ablauf (`not_aus`) | 57 | 67 % | 63 | **92 %** | 5 |
| Kill-Switch: Mengen (`_not_mengen`) | 92 | 55 % | 109 | **84 %** | 17 |
| Kill-Switch: Verkauf (`_not_verkauf`) | 29 | 48 % | 29 | **93 %** | 2 |
| Kill-Switch: Antwort an den Menschen (`_not_bericht`) | 42 | 71 % | 47 | **89 %** | 5 |
| **Swing-Teil gesamt** (17 Funktionen) | 696 | 72 % | 801 | **89 %** | 87 |
| Verkauf von Hand erkennen (`_handverkauf`) | 190 | 62 % | 250 | **80 %** | 49 |
| Hat der Stop im Markt verkauft? (`_stop_hat_verkauft`) | 45 | 51 % | 47 | **87 %** | 6 |
| Richtiges Konto? (`_konto_passt`) | 36 | 89 % | 77 | **95 %** | 4 |

- **Gleichwertig:** Alle Fehler, die kein Test findet. Sie ändern am Ergebnis nichts oder nur etwas Unwichtiges, zum Beispiel `<` statt `<=` bei Kommazahlen oder eine Sekunde mehr Wartezeit. Jeder ist einzeln begründet und gegengelesen (siehe [Zweite Runde](#zweite-runde)). In diesen Prozentzahlen zählen sie als nicht erwischt, in der Tabelle oben sind solche Fehler herausgerechnet. Die Liste steht in `sim/mutation/gleichwertig.json`.
- **Vorher:** Lauf auf GitHub vom 29.12., Bot-Stand `0a9da30` (PR #30), alle Tests von damals ohne die Zufallstests. **Jetzt:** ETF-Modus auf `0ab29f9`, Swing-Teil auf `a317c7a` (beides PR #35). Der Bot ist dazwischen gewachsen, deshalb sind es mehr Fehler.
- **Zeilen, die sich danach bis `4fcce84` geändert haben:** 404 Fehler, 313 erwischt, 90 gleichwertig, 1 offen (den findet jetzt ein Test). Danach bis `33c327a`: 160 Fehler, 141 erwischt, 19 gleichwertig.
- **Selbst nachmessen:** `python -m sim.mutation --datei etf_modus.py`, für eine einzelne Funktion zusätzlich `--funktion _handeln`.
- **Neuen Ablauf schreiben:** Die Hilfen am Anfang von `test_etf_luecken.py` spielen Broker, Uhr, Kurse, einen Menschen in der App und Ausfälle nach. Ein Ablauf ist damit 3 bis 10 Zeilen lang.

## Zweite Runde
Stand 30.12.2026, Bot-Stand `33c327a` (PR #35). 116 neue Abläufe: `tests/test_bot_luecken_2.py` (104, Swing-Teil und Kill-Switch) und `tests/test_etf_luecken_2.py` (12), zusammen rund 15 Sekunden.

**1. Die Liste „gleichwertig“ gegengelesen.** 475 Fehler in 303 Einträgen, jeder gegen den Code gehalten. 19 ändern doch etwas (15 im ETF-Modus, 4 im Swing-Teil), jeder hat jetzt einen Test. Woran es lag:
- „Kommt genau so nicht vor“ stimmte nicht: Genau 1 Euro, genau 2,00 Euro und genau 17:00 Uhr kommen vor.
- Der Kill-Switch läuft neben dem normalen Durchlauf. Was dort „vorher schon gesetzt“ ist, ist es für ihn nicht immer.
- Zwei Fehler, die in `fallen.md` als behoben stehen, hätte niemand bemerkt, wenn sie zurückkommen.

**2. Der Order-Code im Swing-Teil, neu gemessen.** Die große Tabelle oben ist der Stand vor der Härtung (PR #19), seitdem ist fast alles davon neu geschrieben. „Vorher“ heißt hier: mit allen Tests bis `33c327a`.

| Bereich | Fehler | vorher erwischt | jetzt | gleichwertig |
|---|---:|---:|---:|---:|
| Order senden, Kauf | 826 | 85 % | **92 %** | 65 |
| Größe, Kontostand, Wechselkurs | 185 | 80 % | **95 %** | 10 |
| Kauf ohne Antwort, Kaufsperre | 317 | 67 % | **85 %** | 49 |
| Verkauf | 572 | 77 % | **91 %** | 50 |
| Stop im Markt | 422 | 82 % | **93 %** | 30 |
| Abgleich mit dem Depot | 247 | 78 % | **86 %** | 35 |
| Kill-Switch, Tagesgrenze, Pause | 435 | 80 % | **89 %** | 46 |
| Ablauf, Einstieg, Kurse | 542 | 93 % | **95 %** | 25 |
| ETF-Modus (nur geänderte Zeilen) | 105 | 90 % | **92 %** | 8 |
| **gesamt** | 3651 | 82 % | **91 %** | 318 |

Nicht dabei waren die feinsten Fehler, leicht verschobene Zahlen wie 601 statt 600 Sekunden. Sie stecken im [ganzen Lauf](#ganzer-lauf).

**3. Auch die eigenen Einstufungen noch einmal geprüft.** Von 333 waren 31 falsch, auch sie haben jetzt Tests. Die meisten fielen beim zweiten Lesen auf, der Rest in einem Vergleich: Ein Programm spielt 160 zufällige Abläufe (Kurse, Handel von Hand, Ausfälle, Neustarts, Kill-Switch) einmal mit und einmal ohne den Fehler und vergleicht Orders, Depot, Stops, Journal und Meldungen. 281 Fehler sind so geprüft (`zufall.py`, liegt bei Oliver), darunter 84 aus der ersten Runde. Auch dort fiel so noch eine falsche Einstufung auf, die beim Lesen richtig aussah: Der Kill-Switch hätte Stücke eines Menschen verkauft. Ein häufiger Denkfehler war „das räumt der nächste Durchlauf auf“: Kommt vorher ein Neustart oder der Kill-Switch, räumt niemand auf.

Dieselben Zufallsabläufe ohne eingebauten Fehler, 1.390 Stück, prüfen auch den Bot selbst: Aktien eines Menschen, die sofort eingetragen waren, hat er nie verkauft, und keinen eigenen Rest vergessen. Ausgenommen ist der bekannte Fall, dass ein Mensch genau so viele verkauft, wie der Bot hat.

**4. Die gefährlichsten Lücken, die jetzt zu sind.** Vorher hätte kein Test gemerkt, wenn der Bot
- Stücke eines Menschen verkauft oder seinen Stop darauf legt, zum Beispiel nach einem Verkauf ohne Antwort, nach einem Neustart kurz nach dem Verkauf oder wenn die Zahl in `eigene_bestaende.json` nicht stimmt
- einen Trade austrägt, obwohl die Aktie noch da ist, oder den Rest nach einem Teilverkauf ohne Stop vergisst
- beim zweiten Versuch, einen Stop zu setzen, eine Kauf-Order daraus macht
- nach dem Druck auf Kill-Switch oder Pause noch eine Order sendet
- im Kill-Switch nach einem Fehler die nächste Aktie auslässt, oder die ETF-Anteile, wenn der ETF-Modus abstürzt
- den Kill-Switch bei 10 % Verlust vergisst, weil sich seine Datei einmal nicht speichern ließ
- nach dem Start mit zwei Durchläufen gleichzeitig handelt
- im Trockenlauf echte Stops storniert

**5. Was offen bleibt** (leicht verschobene Zahlen und Tageskerzen sind seit dem [ganzen Lauf](#ganzer-lauf) gemessen):
- Alter Intraday-Modus und die Startwerte in `__init__`: nicht gemessen.
- Der Zufallsvergleich fehlt noch für 74 Fehler der ersten Runde im Swing-Teil und für alle im ETF-Modus.

## Was im Geld-Code offen bleibt
Gehört zur großen Tabelle oben (Stand `4816c94`, vor der Härtung).

20 von 1.360 Fehlern, alle ohne Folgen für echtes Geld:

| Stelle | Fehler | Warum kein Test |
|---|---:|---|
| `trading212_client.py:136`, `broker_stop.py:25`, `broker_stop.py:95` | 6 | Wirkt nur in den ersten Sekunden oder Minuten nach dem Einschalten des Rechners und verschiebt dort eine Wartezeit um 1 Sekunde |
| `trading212_client.py:161` | 3 | Trennt „Uhrzeit“ (rund 1,8 Milliarden) von „Sekunden“ (höchstens einige Hundert). Ob die Grenze 1.000.000.000 um 1 verrutscht, ist egal |
| `trading212_client.py:479`, `broker_stop.py:92`, `broker_stop.py:127`, `bot_engine.py:865` | 4 | Rundungs-Toleranz genau auf der Grenze (0,000001 Stück, bei der Schätzung 3 %). Kommt praktisch nicht vor |
| `trading212_client.py:519` | 1 | Kürzt überlange Zeitstempel für Python vor 3.11. Unser Python 3.12 kann das selbst |
| `risk_manager.py:27` | 2 | Betrifft nur krumme Schrittweiten. Das ist der bekannte Fehler 18, der Test dazu kommt mit der Behebung |
| `risk_manager.py:157` | 1 | Untergrenze 0,0001 für den Stop-Abstand. Bei so kleinem Abstand begrenzt immer schon die 40-%-Regel |
| `bot_engine.py:759` | 2 | Sieht nach einer Marktorder öfter als 4-mal nach dem Kaufkurs. Kostet nur ein paar Sekunden |
| `bot_engine.py:1538` | 1 | Nur bei einem Trade ganz ohne Stop im Journal. So einen legt der Bot nicht an |

In den übrigen Bereichen sind 103 offen. Fast alle sitzen in doppelten Absicherungen, bei denen die zweite Stelle den Fehler auffängt, oder in Zählern für Log und Anzeige.

## Gefundene Fehler im Bot
23 Stück, jeder nachgestellt. 22 sind mit PR #19 und #26 behoben, `python tests/test_bot_fruehere_fehler.py` bewacht sie. Zeilen: Stand `4816c94` (PR #8), dort war noch **keiner behoben**. Die letzte Spalte zeigt PR #19 (Bot-Härtung), Stand `c730722`. Was dort offen ist, steht dort auch in `fallen.md` › „Bekannt, nicht behoben“.

| Nr. | Schwere | Stelle | Was passiert | Vorschlag | Härtung |
|---|---|---|---|---|---|
| 1 | hoch | `bot_engine.py:1502` | Lässt sich das Journal nach einem Kauf nicht schreiben (Platte voll, Datei gesperrt), kauft der Bot in jedem Durchlauf noch einmal: ohne Eintrag, ohne Stop. Im Test 4 Käufe in 4 Durchläufen | Alle Einstiege sperren wie nach einem unklaren Kauf, Stop trotzdem setzen | behoben |
| 2 | hoch | `bot_engine.py:918` | Gibt der Broker die Aktien des alten Stops erst nach mehr als 3 Sekunden frei, wird der Verkauf abgelehnt. Der Bot hält ihn für erledigt, die Position bleibt ohne Stop liegen | Vor dem Austragen beim Broker nachsehen, ob die Position weg ist | behoben |
| 3 | hoch | `broker_stop.py:55` | Scheitert das Storno des Stops im Markt, vergisst der Bot ihn trotzdem. Der Verkauf wird abgelehnt und gilt als erledigt | Nur vergessen, wenn das Storno bestätigt ist | behoben |
| 4 | mittel | `bot_engine.py:898` | Wird „Stop im Markt“ ausgeschaltet, während einer liegt, wird er vor dem Verkauf nicht storniert. Folge wie bei 2 | Immer stornieren, wenn einer gemerkt ist | behoben |
| 5 | mittel | `bot_engine.py:155` | Not-Aus-Knopf während eines laufenden Kaufs: Die Order wird danach noch ausgeführt, die Position bleibt offen | Beim Warten auf die Ausführung den Not-Aus prüfen und stornieren | behoben |
| 6 | mittel | `bot_engine.py:709` | Selbst gekaufte Aktien im selben Titel hält der Bot für seinen Kauf und verkauft sie später mit | Bestand vor der Order merken, nur den Zuwachs zählen | behoben |
| 7 | mittel | `bot_engine.py:1589` | Scheitert ein Trend-Verkauf an einer kurzen Störung, versucht der Bot es erst am nächsten Tag wieder | „Heute geprüft“ erst nach dem Verkauf merken | behoben |
| 8 | mittel | `risk_manager.py:50` | Ein Neustart setzt das Tagesverlust-Limit zurück, der Verlust von vorher zählt nicht mehr | Tagesbeginn speichern | behoben |
| 9 | mittel | `bot_engine.py:358` | Ist `equity_guard.json` kaputt (Stromausfall beim Schreiben), ist der Kill-Switch aufgehoben | Kaputt = gesperrt. Datei in einem Zug ersetzen statt überschreiben | behoben |
| 10 | mittel | `bot_engine.py:374` | Lässt sich `equity_guard.json` nicht schreiben, löst der Kill-Switch nie aus, und niemand erfährt es | Hoch auch im Speicher halten, einmal melden | behoben |
| 11 | mittel | `bot_engine.py:1273` | Nach einem Neustart fehlt der Wechselkurs: Gewinn und Verlust stehen in Dollar statt Euro im Journal | Kurs beim Kauf mitspeichern oder neu holen | behoben |
| 12 | mittel | `bot_engine.py:990` | Der Not-Aus-Knopf trägt Dollar-Gewinne als Euro ein und kennt den echten Verkaufskurs nicht | Denselben Weg wie beim normalen Verkauf nutzen (`_close_in_journal`) | behoben |
| 13 | mittel | `bot_engine.py:984` | Not-Aus-Knopf, während das Depot gerade nicht abrufbar ist: Es wird nichts verkauft, obwohl Verkaufen ginge. Der Mensch sieht nur eine Fehlermeldung | Ohne Depot-Abfrage verkaufen, den Kurs danach holen | behoben |
| 14 | mittel | `trading212_client.py:497` | Meldet ein wiederholtes Storno „nicht gefunden“, gilt die Order als storniert. War sie gerade ausgeführt, gibt es eine Position ohne Journal und ohne Stop (auch im Review von PR #8; im Übungskonto bestätigt: 404 heißt nur „nicht mehr offen“) | Dann in der Order-Historie nachsehen, sonst als unklar behandeln | behoben |
| 15 | mittel | `trading212_client.py:280` | Trading 212 liefert `minTradeQuantity` nicht mehr: nur ganze Stück, teure Aktien gar nicht (gefunden von Dilaras Claude, im Übungskonto bestätigt, siehe `architektur.md`) | Schrittweite für Bruchteile festlegen | behoben |
| 16 | niedrig | `risk_manager.py:54` | Meldet der Broker beim ersten Abruf des Tages Kontostand 0, ist das Tagesverlust-Limit den ganzen Tag aus | Startwert erst ab einem Stand über 0 setzen | behoben |
| 17 | niedrig | `bot_engine.py:359` | Freigabe des Kill-Switch über `"halted": false` (so im Code beschrieben, mit PR #8 auch in `betrieb.md`) wirkt nicht, solange das Konto noch 10 % unter dem alten Hoch liegt. Datei löschen wirkt | Bei der Freigabe auch das Hoch neu setzen, oder in `betrieb.md` nur noch „Datei löschen“ nennen | Anleitung berichtigt |
| 18 | niedrig | `risk_manager.py:25` | Schrittweiten wie 0,05 oder 0,25: Stückzahl wird ungültig oder aufgerundet | Durch die Schrittweite teilen, abrunden, wieder malnehmen | behoben mit PR #26 |
| 19 | niedrig | `bot_engine.py:718` | Eine Kauf-Order liegt fast 1 Minute im Markt statt der eingestellten 20 Sekunden | Echte Zeit messen statt Durchgänge zählen. In `test_doppelte_orders.py` ist `sleep` abgeschaltet, dort muss dann die Uhr mitlaufen | behoben mit PR #26 |
| 20 | niedrig | `bot_engine.py:1076` | Liefert Yahoo nur alte Tageskerzen, gelten sie als frisch. Der Bot kann auf ein zwei Wochen altes Signal kaufen | Datum der letzten Kerze prüfen | behoben mit PR #26 |
| 21 | niedrig | `bot_engine.py:918` | Teil einer Position von Hand verkauft: Der Verkauf der alten Menge wird abgelehnt, der Rest wird vergessen | Menge vom Broker nehmen | behoben |
| 22 | niedrig | `broker_stop.py:80` | Bei mehreren Positionen: Ein ausgelöster Stop im Markt wird zu früh vergessen, das Journal bekommt einen geschätzten Kurs | Erst abgleichen, dann vergessen | behoben |
| 23 | niedrig | `bot_engine.py:862` | Sind Euro und Dollar fast gleich viel wert, landet der Erlös in Euro als Dollar-Kurs im Journal | Umrechnung nicht am Zahlenwert erraten | behoben mit PR #26 |

- **Gegenprobe:** Alle 23 in einer Wegwerf-Kopie grob behoben. Die Liste meldet dann 23-mal „BEHOBEN“, alle anderen neuen Tests bleiben grün. Auch auf PR #19 sind sie alle grün. Die neuen Tests stehen der Behebung also nicht im Weg.
- **Annahme bei 2 bis 4:** Trading 212 lehnt den Verkauf reservierter Aktien mit demselben Text ab wie den Verkauf fehlender (`selling-equity-not-owned`). Ungeprüft, im Übungskonto nachsehen.
- **Weitere Wege** zu doppelten oder vergessenen Orders (HTTP 408, Absturz zwischen Order und Journal, unklarer Verkauf ein zweites Mal) stehen im Kommentar zu PR #8 vom 2026-12-27. Die Härtung behebt sie mit.

## Grenzen
- Die Tabellen unter „Erste Messung“, „ETF-Modus“ und „Zweite Runde“ zeigen ältere Stände des Bots. Für heute gilt der [ganze Lauf](#ganzer-lauf).
- Trading 212 ist nachgebaut, nach der API-Doku. Verhält sich der echte Broker anders, merkt das kein Test. Das zeigt nur das Übungskonto.
- Die Quote sagt, ob Änderungen am Code auffallen. Sie sagt nichts darüber, ob die Strategie Geld verdient.
- Nicht geprüft: alter Intraday-Modus, Dashboard, Startwerte in `BotEngine.__init__`.
- Neue Dateien und Funktionen (z. B. aus PR #19 oder dem ETF-Modus) in `sim/mutation/ziele.py` eintragen, sonst werden sie nicht geprüft.
