# Betrieb

Stand: 2026-12-12 · Wo der Bot gerade läuft: `../stand.md`

## Nie zwei Live-Instanzen
1. Vor einem Start woanders den laufenden Bot beenden und prüfen, dass kein Python-Prozess mehr läuft.
2. Auf jedem Rechner, der nicht handeln soll: `ENABLE_LIVE_TRADING=false` in der `.env` und `auto_start=false`.
3. Neustarts möglichst ohne offene Position. Der Software-Stop wirkt nur, solange der Bot läuft.

## Start
- **Mac:** in der `.venv` `caffeinate -is python run.py`
- **Windows:** `.\.venv\Scripts\Activate.ps1`, dann `python run.py`
- **`auto_start`** in `settings.json`: bei `true` startet die Engine mit dem Programm, bei `false` erst per Knopf im Dashboard.
- Python 3.12, `pip install -r requirements.txt`.

## Nicht im Repo
`.env`, `data/` (Journal, Kerzen, Broker-Stops), `.venv/`, Backups. Jeder Rechner hat also sein eigenes Journal. Die `.env` nie über Git oder Chat weitergeben.

## Server `tradebot-1`
- Hetzner, Nürnberg, Ubuntu 24.04. Adresse und Zugang hat Oliver, sie stehen bewusst nicht hier.
- Anmeldung nur per SSH-Schlüssel, Root und Passwort gesperrt, Firewall nur SSH offen, automatische Updates mit Neustart um 02:30 UTC.
- Bot in `/opt/tradebot/trading212-bot`, Benutzer `tradebot`, Dienst `tradebot.service` (ausgeschaltet).
- Das Dashboard ist nur über einen SSH-Tunnel erreichbar, nie offen ins Internet stellen.
- Der Server darf das Repo nur lesen.
- `settings.json` weicht dort bewusst ab (`auto_start=false`, mit `git update-index --skip-worktree` festgehalten). Ändert ein Pull diese Datei, bricht er ab. Dann von Hand lösen und `auto_start=false` erhalten.

## Umschaltung Mac → Server (nur wenn Dilara es entscheidet)
1. Möglichst ohne offene Position. Bot auf dem Mac beenden, `auto_start` und Live-Handel dort ausschalten.
2. `data/` vom Mac auf den Server übertragen (Journal, Broker-Stops).
3. `.env` auf dem Server füllt Dilara oder Oliver selbst aus.
4. Dienst einschalten, Dashboard prüfen, erst dann Live-Handel einschalten.
5. `stand.md` und `entscheidungen.md` aktualisieren.

## Geplante Agenten in Dilaras Claude-Konto
Tagesbericht (ca. 9:00) und News-Agent. Den Watchdog-Agenten hat Dilara löschen lassen.
