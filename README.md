# Trading212-Bot

Handels-Bot für ein **Trading 212 Invest-Konto** (EUR, nur Aktien, nur Long, kein CFD).
Gemeinsames Projekt von Dilara und Oliver. Stand dieser Datei: 2026-12-27.

> **Echtes Geld.** Keine Anlageberatung, keine Gewinngarantie. Die Swing-Strategie hat die
> Backtest-Gates bisher **nicht** bestanden (`gemeinsam/wissen/backtests.md`). Neue Rechner und
> neue Schlüssel immer zuerst im Übungskonto (`practice`) testen.

## Wo steht was
Dieses README erklärt Einrichtung und Start. Was gerade gilt, steht in `gemeinsam/`:

| Datei | Inhalt |
|---|---|
| `CLAUDE.md` | Einstieg und harte Regeln (für Menschen und Claude) |
| `gemeinsam/stand.md` | Wo der Bot läuft, Modus, Version |
| `gemeinsam/entscheidungen.md` | Bestätigte Entscheidungen (Risiko, Märkte, Live) |
| `gemeinsam/wissen/strategie.md` | Regeln, Filter, Risiko, Gates |
| `gemeinsam/wissen/betrieb.md` | Rechner, Start, Stopp, Einstellungen, Deploy |
| `gemeinsam/wissen/architektur.md` | Module, Datenquellen, Trading-212-API |
| `gemeinsam/wissen/fallen.md` | Bekannte Fehler und Lehren |

Steht hier etwas anderes als dort, gilt `gemeinsam/`.

## Strategie in Kürze
Tages-Swing (`strategy_mode: "swing"`, Code `app/strategy/swing_pullback.py`), Details in `gemeinsam/wissen/strategie.md`:

- **Nur US-Aktien** (`swing_allowed_markets: ["US"]`), **höchstens 1 Position**.
- Marktfilter: S&P 500 (`^GSPC`) über steigendem SMA50. Nur die stärksten 40 % nach 63-Tage-Rendite.
- Einstieg: Rücksetzer zur EMA9 im Aufwärtstrend, dann Ausbruch über das Hoch der Signalkerze (Limit-Order).
- Ausstieg: Stop unter dem Rücksetzer-Tief, Breakeven bei +1R, Nachziehen mit 3 ATR, Verkauf bei Tagesschluss unter EMA10, Sicherheitsziel 8R.
- Risiko: **0,75 % pro Trade**, höchstens 40 % des Kontos je Position.
- **Kill-Switch 10 % unter dem Hoch**: keine neuen Einstiege bis zu Dilaras Freigabe.
- Stop doppelt: Software-Stop im Bot und Stop-Order beim Broker (`swing_broker_stop_enabled`).

Der alte 5-Minuten-Modus (`"intraday"`) ist noch im Code, wird aber nicht genutzt.

## Einrichtung
Python 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env               # dann .env ausfüllen
```

Welche Variablen es gibt, steht in `.env.example`. Die `.env` kommt nie ins Repo, in einen Chat oder auf einen Screenshot.
Echte Orders gehen nur an den Live-Endpunkt, wenn **beide** Schalter gesetzt sind: `T212_ENVIRONMENT=live` und `ENABLE_LIVE_TRADING=true`. Sonst arbeitet der Bot gegen das Übungskonto.

## Einstellungen
| Datei | Im Repo | Inhalt |
|---|---|---|
| `app/config.py` (`DEFAULT_SETTINGS`) | ja | Standardwerte, nur Rückfall |
| `settings.json` | ja | Gemeinsame Werte. Das Programm schreibt sie nie. Änderung nur per Branch und PR |
| `settings.local.json` | nein | Abweichungen dieses Rechners, z. B. `{"auto_start": false}`. Das Dashboard speichert nur hierhin |

Wirksam ist: Standard ← `settings.json` ← `settings.local.json` (rechts gewinnt).
Wirksame Werte ansehen: `python settings_trennen.py` (liest nur).
`settings.json` nie löschen oder umbenennen (Grund: `gemeinsam/wissen/fallen.md`).

Die Watchlist steht in `watchlist.json`. Jeder Eintrag hat `yf_symbol`, `t212_ticker`, `name` und `market` (`US` oder `EU`).
Neue Trading-212-Ticker prüfen mit `python check_universe.py` (nur lesend).

## Tests
Vor jedem Neustart nach einer Code-Änderung:

```bash
python tests/test_engine_paths.py
python tests/test_swing.py
```

Die übrigen Dateien in `tests/` laufen genauso (`python tests/<datei>.py`). Alle arbeiten ohne Netzwerk und ohne Konto.

## Start
**Nie zwei Live-Instanzen auf einem Konto.** Wo der Bot gerade live läuft, steht in `gemeinsam/stand.md`. Vor einem Start dort nachsehen.

- Mac: Doppelklick auf `Bot-starten.command`. Das hält den Mac wach und startet den Bot nach einem Ende nach 15 s neu. Ohne Skript geht `caffeinate -is python run.py`.
- Windows: `python run.py` in der aktiven `.venv`.
- Dashboard: `http://127.0.0.1:8000`. Nie ungeschützt ins Internet stellen (Basic-Auth über `DASHBOARD_USERNAME` und `DASHBOARD_PASSWORD`).
- `auto_start: true` startet die Engine mit dem Programm, sonst per Knopf im Dashboard.

Stoppen, Server und Deploy: `gemeinsam/wissen/betrieb.md`.

## Dashboard
- **Start, Pause, Weiter**: Pause heißt keine neuen Einstiege, offene Positionen werden weiter überwacht.
- **Kill-Switch**: stoppt den Bot und verkauft die Bot-Positionen per Market-Order.
- Einstellungen und Watchlist bearbeiten. Beim Speichern landen nur Abweichungen in `settings.local.json`.
- Journal (`data/journal.db`) mit CSV-Export.

## Aufbau
```
app/
  main.py              FastAPI-Backend und Dashboard-Auslieferung
  static/index.html    Dashboard
  config.py            .env, Standardwerte, settings.json/settings.local.json, Watchlist
  bot_engine.py        Hintergrund-Schleife, Swing- und Intraday-Pfad, Kill-Switch
  strategy/            Strategien (swing_pullback.py ist aktiv)
  risk_manager.py      Positionsgröße, Stops
  broker_stop.py       Stop-Orders beim Broker
  trading212_client.py Trading-212-API
  market_data.py       Kursdaten (Yahoo, optional Twelve Data)
  journal.py           SQLite-Journal
datahub/               Kerzen-Datenbank (data/datahub.db)
sim/                   Simulation, Papierhandel, Taktik-Labor
tests/                 Tests ohne Netzwerk
gemeinsam/             Gemeinsames Gedächtnis: Stand, Entscheidungen, Wissen
claude/                Archiv bis 2026-12-12, nur zum Nachschlagen
```

## Haftung
Ohne Gewähr, Nutzung auf eigenes Risiko.
