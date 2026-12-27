#!/bin/bash
# Generalprobe für server/uebungsbot.sh: stellt den Server nach und spielt jeden Befehl durch, auch die, die scheitern müssen.
# Läuft nur auf GitHub-Rechnern (.github/workflows/server-probe.yml). Die sind wie der Server (Ubuntu 24.04, systemd) und
# werden danach gelöscht. Kein Schlüssel, kein Konto: demo.trading212.com zeigt hier auf den Nachbau aus den Tests.
set -Eeuo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "Nur für GitHub-Rechner: Das Skript verändert das System."; exit 1; }
trap 'echo "PROBE GESCHEITERT in Zeile $LINENO"; sudo journalctl -u tradebot-uebung -n 40 --no-pager -o cat || true; tail -20 /tmp/t212.log || true' ERR

HIER=$(readlink -f "$(dirname "${BASH_SOURCE[0]}")/..")
BASIS=/opt/tradebot
ZIEL=$BASIS/uebungsbot
export WARTEN=60                                    # der Nachbau antwortet sofort, da reicht eine Minute

schritt() { echo; echo "=== $*"; }
bot() { bash "$HIER/server/uebungsbot.sh" "$@"; }
muss() { "$@" || { echo "FEHLT: $*"; return 1; }; }
darf_nicht() {                                      # darf_nicht "erwarteter Text" befehl ...
  local text=$1 aus; shift
  if aus=$("$@" 2>&1); then echo "$aus"; echo "HÄTTE SCHEITERN MÜSSEN: $*"; return 1; fi
  grep -qF "$text" <<<"$aus" || { echo "$aus"; echo "FALSCHER GRUND, erwartet: $text"; return 1; }
  echo "abgelehnt wie gewollt: $text"
}
als() { sudo -H -u tradebot "$@"; }
prozess() { systemctl show -p MainPID --value tradebot-uebung; }
fassung() { als git -C "$ZIEL" rev-parse HEAD; }

schritt "Server nachstellen"
sudo useradd --system --home-dir $BASIS --create-home --shell /usr/sbin/nologin tradebot
sudo chmod 750 $BASIS
git config --global user.name Probe; git config --global user.email probe@example.invalid
W=$(mktemp -d)                                      # Klon, in dem gute und schlechte neue Fassungen entstehen
git clone --quiet "$HIER" "$W/repo"
cd "$W/repo"
START=$(git rev-parse HEAD)
git checkout --quiet -b gut;    echo "probe" >> README.md;                                   git commit --quiet -am "gute Fassung";     GUT=$(git rev-parse HEAD)
git checkout --quiet -b kaputt "$START"; echo "raise SystemExit('kaputt')" > run.py;         git commit --quiet -am "startet nicht";    KAPUTT=$(git rev-parse HEAD)
git checkout --quiet -b rot "$START";    echo "raise SystemExit(1)" > tests/test_swing.py;   git commit --quiet -am "Test ist rot";     ROT=$(git rev-parse HEAD)
git checkout --quiet -b anfang "$START"
sudo git clone --quiet --bare "$W/repo" $BASIS/github.git
sudo chown -R tradebot:tradebot $BASIS/github.git
als git clone --quiet $BASIS/github.git $BASIS/trading212-bot
KLON_VORHER=$(als git -C $BASIS/trading212-bot rev-parse HEAD)
cd "$HIER"

schritt "Trading 212 nachstellen (HTTPS, eigene Zertifikatsstelle)"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=Probe" -keyout "$W/ca.key" -out "$W/ca.crt" 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=demo.trading212.com" -keyout "$W/t.key" -out "$W/t.csr" 2>/dev/null
openssl x509 -req -in "$W/t.csr" -CA "$W/ca.crt" -CAkey "$W/ca.key" -days 2 -extfile <(echo "subjectAltName=DNS:demo.trading212.com") -out "$W/t.crt" 2>/dev/null
sudo cp "$W/ca.crt" /usr/local/share/ca-certificates/probe.crt; sudo update-ca-certificates >/dev/null
echo "127.0.0.1 demo.trading212.com live.trading212.com" | sudo tee -a /etc/hosts >/dev/null
sudo mkdir -p /etc/systemd/system/tradebot-uebung.service.d
printf '[Service]\nEnvironment=SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt\n' | sudo tee /etc/systemd/system/tradebot-uebung.service.d/probe.conf >/dev/null

schritt "pruefen, bevor es etwas gibt"
bot pruefen
darf_nicht "nicht eingerichtet" bot status
darf_nicht "nicht eingerichtet" bot starten

schritt "einrichten"
darf_nicht "gibt es nicht" bot einrichten 0123456789012345678901234567890123456789
bot einrichten "$START"
darf_nicht "gibt es schon" bot einrichten "$START"
muss test "$(systemctl is-active tradebot-uebung || true)" = inactive
darf_nicht "Zugangsdaten fehlen" bot starten

schritt "Broker-Nachbau starten"
sudo "$ZIEL/.venv/bin/python" "$HIER/server/probe_t212.py" "$W/t.crt" "$W/t.key" >/tmp/t212.log 2>&1 &
for _ in $(seq 30); do curl -s -o /dev/null https://demo.trading212.com/api/v0/equity/account/info && break; sleep 1; done
muss test "$(curl -s -o /dev/null -w '%{http_code}' https://demo.trading212.com/api/v0/equity/account/info)" = 401

schritt "schluessel"
printf 'T212_ENVIRONMENT=live\nENABLE_LIVE_TRADING=true\nT212_API_KEY=probe\nT212_API_SECRET=probe\n' > "$W/echt.env"
printf 'T212_ENVIRONMENT=practice\r\nT212_API_KEY=probe\r\nT212_API_SECRET=probe-geheim\r\n' > "$W/uebung.env"   # mit Windows-Zeilenenden
darf_nicht "nicht T212_ENVIRONMENT=practice" bot schluessel < "$W/echt.env"
muss sudo test ! -e "$ZIEL/.env"
bot schluessel < "$W/uebung.env"
muss test "$(sudo stat -c '%a %U %G' "$ZIEL/.env")" = "600 tradebot tradebot"

schritt "starten"
bot starten | tee "$W/start.txt"
muss grep -q "Umgebung: PRACTICE" "$W/start.txt"
sudo journalctl -u tradebot-uebung --no-pager -o cat > "$W/dienst.txt"
if grep -q "probe-geheim" "$W/start.txt" "$W/dienst.txt" /tmp/t212.log; then echo "SCHLÜSSEL IM PROTOKOLL"; false; fi
muss test "$(ps -o user= -p "$(prozess)")" = tradebot
ss -Hltn 'sport = :8010' | tee "$W/port.txt"
muss grep -q "127.0.0.1:8010" "$W/port.txt"
muss test "$(wc -l < "$W/port.txt")" = 1
muss test "$(systemctl is-enabled tradebot-uebung)" = enabled
muss grep -q "GET /api/v0/equity" /tmp/t212.log

schritt "Der Bot stirbt: Er muss von selbst wiederkommen"
ALT=$(prozess); sudo kill -9 "$ALT"; sleep 30
muss test "$(prozess)" != "$ALT"
muss test "$(prozess)" != 0
sleep 20; bot status | tee "$W/status.txt"
muss grep -q "Neustarts: 1" "$W/status.txt"

export TESTS="test_engine_paths test_swing"         # ab hier reichen die kurzen Tests
schritt "aktualisieren: gute Fassung"
bot aktualisieren "$GUT"
muss test "$(fassung)" = "$GUT"

schritt "aktualisieren: Test rot. Der laufende Bot darf davon nichts merken"
ALT=$(prozess)
darf_nicht "ist rot" bot aktualisieren "$ROT"
muss test "$(prozess)" = "$ALT"
muss test "$(fassung)" = "$GUT"

schritt "aktualisieren: Fassung startet nicht. Es muss zurück zur alten gehen"
darf_nicht "Zurückgenommen" bot aktualisieren "$KAPUTT"
muss test "$(fassung)" = "$GUT"
muss systemctl is-active --quiet tradebot-uebung
muss sudo test ! -e $BASIS/uebungsbot-pruefung

schritt "Handschrift im Ordner: nicht überschreiben"
echo "von Hand" | als tee -a "$ZIEL/watchlist.json" >/dev/null
darf_nicht "von Hand geändert" bot aktualisieren "$START"
als git -C "$ZIEL" checkout --quiet -- watchlist.json

schritt "einspielen: data/ vom PC übernehmen"
marke() { sudo python3 -c "import sqlite3; print(sqlite3.connect('$ZIEL/data/journal.db').execute(\"select count(*) from sqlite_master where name = 'marke'\").fetchone()[0])"; }
bot stoppen
muss test "$(systemctl is-active tradebot-uebung || true)" = inactive
muss test "$(systemctl is-enabled tradebot-uebung || true)" = disabled
mkdir "$W/data"; sudo cp -r "$ZIEL/data/." "$W/data"; sudo chown -R "$USER" "$W/data"
python3 -c "import sqlite3; d = sqlite3.connect('$W/data/journal.db'); d.execute('create table marke (x)'); d.commit()"
tar -C "$W/data" -cf "$W/data.tar" .
echo "kein Journal" > "$W/data/journal.db"; tar -C "$W/data" -cf "$W/schlecht.tar" .
muss test "$(marke)" = 0
bot starten >/dev/null
darf_nicht "läuft" bot einspielen < "$W/data.tar"
bot stoppen
darf_nicht "nicht heil angekommen" bot einspielen < "$W/schlecht.tar"
bot einspielen < "$W/data.tar"
muss test "$(marke)" = 1
muss test "$(sudo ls $BASIS/papierkorb | wc -l)" = 2
bot starten >/dev/null
muss test "$(marke)" = 1
bot stoppen

schritt "Jemand trägt echtes Geld ein: Der Dienst darf nicht starten"
als cp "$ZIEL/.env" "$ZIEL/.env.gut"
sudo install -m 600 -o tradebot -g tradebot "$W/echt.env" "$ZIEL/.env"
darf_nicht "nicht practice" bot starten
muss test "$(systemctl is-active tradebot-uebung || true)" != active
als mv "$ZIEL/.env.gut" "$ZIEL/.env"

schritt "entfernen: nichts geht verloren, der vorhandene Klon bleibt unberührt"
bot entfernen
muss sudo test ! -e "$ZIEL"
muss test "$(sudo ls $BASIS/papierkorb | wc -l)" = 3
muss test "$(als git -C $BASIS/trading212-bot rev-parse HEAD)" = "$KLON_VORHER"
muss test -z "$(als git -C $BASIS/trading212-bot status --porcelain)"
darf_nicht "nicht eingerichtet" bot status

echo; echo "PROBE BESTANDEN"
