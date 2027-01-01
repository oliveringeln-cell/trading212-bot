#!/bin/bash
# Nachsehen, sonst nichts. Auf dem Server hängt dieses Skript fest an einem eigenen SSH-Schlüssel („Lesezugang“,
# angelegt mit uebungsbot.sh lesezugang). Wer den Schlüssel hat, kann genau vier Dinge:
#
#   status   Server, Dienste, Stand des Übungs-Bots, letzte Warnungen, Fahrplan, Wächter. Kein Schlüssel, und kein Kontostand. (Aus Stückzahl, Kurs und Ziel
#            ließe er sich ausrechnen. Es ist Spielgeld.)
#   daten    data/ des Übungs-Bots als tar, für das Zeugnis (python -m sim.uebung). Die .env liegt nicht darin, Kontostände schon.
#            Das Paket gehört also nie ins Repo. Bricht der Befehl ab, ist es unvollständig: Rückgabewert prüfen.
#   status-echt   Stand des echten Bots, dasselbe wie „echtbot.sh status“: ohne Schlüssel, Kontostand und Stückzahlen.
#   daten-echt    data/ des echten Bots als tar. Schlüssel liegen nicht darin, der ECHTE Kontostand schon.
#
# Starten, stoppen oder ändern geht damit nicht, auch kein Tunnel zum Dashboard. Deshalb braucht der Schlüssel keine
# Passphrase, und ein Programm darf damit alle paar Stunden nachsehen.
set -uo pipefail
cd /

ZIEL=/opt/tradebot/uebungsbot
PYTHON=/opt/tradebot/uebungsbot-pakete/aktuell/bin/python
DIENST=tradebot-uebung
ECHT=/opt/tradebot-echt                 # der echte Bot. Diesen Ordner darf außer root und dem Bot niemand lesen
# Alles, was aus dem Ordner des Bots kommt, läuft als sein Benutzer. Er darf dort ohnehin alles, sonst aber nichts.
bot_python() { sudo -n -H -u tradebot env -C "$ZIEL" PYTHONIOENCODING=utf-8 "$PYTHON" "$@"; }

status() {
  echo "Server: $(date '+%d.%m.%Y %H:%M %Z'), an seit $(uptime -s), Platte $(df -h /opt | awk 'NR==2{print $4}') frei," \
       "Speicher $(free -h | awk 'NR==2{print $7}') frei, Neustart nötig: $([ -f /run/reboot-required ] && echo ja || echo nein)"
  local d
  for d in $DIENST tradebot tradebot-sim; do
    echo "Dienst $d: $(systemctl is-active "$d"), seit $(systemctl show -p ActiveEnterTimestamp --value "$d")," \
         "Neustarts: $(systemctl show -p NRestarts --value "$d")"
  done
  if ! sudo -n test -f "$ZIEL/settings.local.json"; then echo "Übungs-Bot: nicht eingerichtet"; return 1; fi
  echo "Fassung: $(sudo -n -H -u tradebot git -C "$ZIEL" log -1 --format='%h %cs %s')"
  local ergebnis=0
  bot_python server/uebung_status.py 8 || ergebnis=$?
  echo "Warnungen und Fehler im Log, letzte 24 Stunden:"
  sudo -n journalctl -u $DIENST --since=-24h --no-pager -o cat | { grep -E '\[(WARNING|ERROR|CRITICAL)\]' || true; } | bot_python -c '
import sys
sys.path.insert(0, "server")
from uebung_status import ohne_kontostand
zeilen = [ohne_kontostand(z.rstrip()) for z in sys.stdin]
print("  ", len(zeilen), "Zeilen, die letzten:" if zeilen else "keine Zeilen")
for z in zeilen[-6:]:
    print("  ", z[:240])'
  if [ -f /etc/tradebot-uebung-plan.csv ]; then python3 -I -X utf8 /usr/local/sbin/uebungsbot-plan zeigen; fi
  if [ -f /usr/local/sbin/uebungsbot-waechter ]; then sudo -n -H -u tradebot python3 -I -B -X utf8 /usr/local/sbin/uebungsbot-waechter zustand uebung; fi
  return $ergebnis
}

status_echt() {                         # das Skript dort gehört root, kein Bot kann es ändern
  sudo -n bash "$ECHT/bot/server/echtbot.sh" status
}

daten() {                               # $1 = Benutzer des Bots, $2 = sein Ordner, $3 = sein Python
  # Der Bot läuft weiter und schreibt vielleicht gerade. Deshalb kommt das Journal über die Sicherung von SQLite heraus
  # und jede andere Datei in einem Stück.
  sudo -n -H -u "$1" env -C "$2" PYTHONIOENCODING=utf-8 "$3" - <<'EOF'
import io
import pathlib
import sqlite3
import sys
import tarfile
import tempfile
from contextlib import closing

with tempfile.TemporaryDirectory() as ordner, tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
    for datei in sorted(pathlib.Path("data").iterdir()):
        if not datei.is_file() or ".log" in datei.name or datei.name.endswith((".tmp", "-journal", "-wal", "-shm")):
            continue
        try:
            zeit = datei.stat().st_mtime
            if datei.suffix == ".db":
                kopie = pathlib.Path(ordner) / datei.name
                with closing(sqlite3.connect(f"file:{datei.as_posix()}?mode=ro", uri=True, timeout=20)) as von, closing(sqlite3.connect(kopie)) as nach:
                    von.backup(nach)
                inhalt = kopie.read_bytes()
            else:
                inhalt = datei.read_bytes()
        except FileNotFoundError:                       # zwischen Auflisten und Lesen verschwunden
            continue
        zeile = tarfile.TarInfo(datei.name)
        zeile.size, zeile.mtime, zeile.mode = len(inhalt), zeit, 0o600
        tar.addfile(zeile, io.BytesIO(inhalt))
EOF
}

sudo -n true 2>/dev/null || { echo "sudo verlangt hier ein Passwort, damit geht der Lesezugang nicht" >&2; exit 3; }
# SSH_ORIGINAL_COMMAND ist, was am anderen Ende hinter der Adresse steht. Es wird nur verglichen, nie ausgeführt.
wunsch=${SSH_ORIGINAL_COMMAND:-status}
case "$wunsch" in *-echt) sudo -n test -f "$ECHT/bot/settings.local.json" || { echo "Echter Bot: nicht eingerichtet"; exit 1; } ;; esac
case "$wunsch" in
  status)      status ;;
  daten)       daten tradebot "$ZIEL" "$PYTHON" ;;
  status-echt) status_echt ;;
  daten-echt)  daten tradebot-echt "$ECHT/bot" "$ECHT/pakete/aktuell/bin/python" ;;
  *) echo "Dieser Schlüssel darf nur nachsehen: status, daten, status-echt oder daten-echt" >&2; exit 2 ;;
esac
