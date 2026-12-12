#!/bin/bash
# Doppelklick startet den Trading212-Bot (haelt den Mac wach, startet bei Absturz neu).
cd "$(dirname "$0")" || exit 1
if [ -f .venv/bin/activate ]; then source .venv/bin/activate; fi
if lsof -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Bot laeuft bereits auf Port 8000. Dashboard: http://127.0.0.1:8000"; sleep 5; exit 0
fi
echo "Starte Bot ... Dashboard: http://127.0.0.1:8000  (Fenster offen lassen, Beenden mit Ctrl+C)"
( sleep 6; open "http://127.0.0.1:8000" ) &
while true; do
  caffeinate -is python run.py
  echo "Bot beendet ($(date)). Neustart in 15 Sekunden (Ctrl+C zum Abbrechen) ..."
  sleep 15
done
