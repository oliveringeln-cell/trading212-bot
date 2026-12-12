# Fix: Bot startete nach Neustart nie automatisch (Trading-Pause seit 17.09.)

## Anlass
Seit dem 17.09.2026, 11:00 Uhr keine einzige neue Order mehr im Trading-Journal, obwohl `ENABLE_LIVE_TRADING=true` und die Uhr weiterlief. Kein Fehler, kein Crash.

## Ursache
`app/main.py` hat die Bot-Engine **nie automatisch** beim Hochfahren von uvicorn gestartet. Die Engine läuft erst, nachdem jemand im Dashboard auf "Start" klickt bzw. `POST /api/start` aufruft. Das Setting `"auto_start": false` in `settings.json` / `config.py` (`DEFAULT_SETTINGS`) sah so aus, als würde es das steuern — wurde im Code aber nirgends ausgelesen. Totes Setting ohne Wirkung.

Am 17.09. wurde der Bot-Prozess für den Fix `fix-strategie-rauschen-2026-09-17.md` neu gestartet (der letzte geschlossene Trade davor war 09:00 Uhr desselben Tages) — danach wurde nie wieder manuell "Start" gedrückt. Der Bot lief als Server (Dashboard erreichbar, keine Fehler), aber die Trading-Loop war im Status `STOPPED`.

Zusätzlicher Auslöser diesmal: Umzug des Projektordners von `~/Downloads/trading212-bot` nach `~/Desktop/trading212-bot` erforderte ebenfalls einen Prozess-Neustart (plus Neuanlage der `.venv`, die nicht mitgezogen wurde, da sie absolute Pfade zum alten Ordner enthält).

## Umgesetzte Änderungen
- **app/main.py**: Neuer `@app.on_event("startup")`-Hook `_auto_start_if_configured()`. Liest `load_settings()["auto_start"]` beim Server-Start; ist es `true`, wird `get_engine().start()` automatisch aufgerufen (inkl. Logging). Ist es `false`, bleibt der Bot bewusst gestoppt (Log-Hinweis), bis manuell gestartet wird. Backup: `app/main.py.bak_autostart`.
- **settings.json**: `auto_start` von `false` auf `true` gesetzt (Nutzerin wollte das Verhalten aktiv), damit die Engine künftig jeden Prozess-Neustart automatisch übersteht. Backup: `settings.json.bak3`.

## Verifiziert
- `python3 -m py_compile app/main.py` → OK.
- Funktionslogik nur per Codelesung geprüft (kein Live-Testlauf aus dieser Session heraus möglich, da FastAPI/uvicorn nur auf dem Mac der Nutzerin laufen, nicht in der Session-Umgebung).

## Offene Punkte / nächste Schritte
- Nach dem nächsten manuellen Bot-Start im Terminal (`caffeinate -is python run.py`, `pip install -r requirements.txt` in der neuen `.venv` auf dem Desktop-Pfad nötig) im Dashboard/Log bestätigen, dass die Engine automatisch auf `RUNNING` geht, statt auf `STOPPED` stehen zu bleiben.
- Falls `auto_start` künftig doch wieder bewusst auf `false` gesetzt wird (z.B. um nach einem Fix erst manuell zu prüfen, bevor live gehandelt wird): das ist jetzt ein echter, wirksamer Schalter — nicht mehr totes Setting.
- Größere strukturelle Punkte weiterhin offen (siehe `bewertung-strategie-ideen-2026-09-16.md`).
