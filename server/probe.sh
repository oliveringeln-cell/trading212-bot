#!/bin/bash
# Generalprobe für server/uebungsbot.sh: stellt den Server nach und spielt jeden Befehl durch, auch die, die scheitern müssen.
# Läuft nur auf GitHub-Rechnern (.github/workflows/server-probe.yml). Die sind wie der Server (Ubuntu 24.04, systemd) und
# werden danach gelöscht. Kein Schlüssel, kein Konto: demo.trading212.com zeigt hier auf den Nachbau aus den Tests, ntfy.sh auf probe_ntfy.py.
set -Eeuo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "Nur für GitHub-Rechner: Das Skript verändert das System."; exit 1; }
trap 'echo "PROBE GESCHEITERT in Zeile $LINENO"; sudo journalctl -u tradebot-uebung -n 40 --no-pager -o cat || true; sudo journalctl -u tradebot-uebung-plan -n 20 --no-pager || true; tail -20 /tmp/t212.log || true; sudo journalctl -u tradebot-uebung-waechter -n 20 --no-pager -o cat || true; tail -20 /tmp/ntfy.log || true' ERR

HIER=$(readlink -f "$(dirname "${BASH_SOURCE[0]}")/..")
BASIS=/opt/tradebot
ZIEL=$BASIS/uebungsbot
PAKETE=$BASIS/uebungsbot-pakete
export PROBE_WARTEN=60                              # der Nachbau antwortet sofort, da reicht eine Minute

schritt() { echo; echo "=== $(date +%H:%M:%S) $*"; }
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
aktuell() { als readlink "$PAKETE/aktuell"; }       # die benutzte Python-Umgebung
im_korb() { sudo ls $BASIS/papierkorb 2>/dev/null | wc -l; }
fassung_bauen() { git commit --quiet -am "$1"; git rev-parse HEAD; }           # was in $W/repo geändert ist, wird zur neuen Fassung
# Für den Wächter:
NTFY=10.123.0.2                                     # hier antwortet der Nachbau von ntfy.sh
UHR=/opt/probe-uhr                                  # um so viele Sekunden geht die Uhr von ntfy und vom Wächter vor
THEMA=geheimes-thema-4711                           # so geheim wie ein Passwort
ntfy() { curl -fsS "http://127.0.0.1:8098/$1" && echo; }                       # siehe probe_ntfy.py
handy() { ntfy handy; }                             # was geklingelt hat: ALARM, FEHLER, ENTWARNUNG
alarm_in() { ntfy "alarm?bot=uebung"; }             # Minuten, bis er klingelt. „-“ = keiner gestellt
es_ist() { echo $(($(date -d "TZ=\"Europe/Berlin\" $1" +%s) - $(date +%s))) | sudo tee $UHR.neu >/dev/null; sudo mv $UHR.neu $UHR; }      # $1 = deutsche Zeit
nachsehen() { sudo systemctl restart tradebot-uebung-waechter.service 2>/dev/null || true; }      # so, als hätte ihn der Zeitgeber geweckt

schritt "Server nachstellen"
sudo useradd --system --home-dir $BASIS --create-home --shell /usr/sbin/nologin tradebot
sudo chmod 750 $BASIS
git config --global user.name Probe; git config --global user.email probe@example.invalid
W=$(mktemp -d)                                      # Klon, in dem gute und schlechte neue Fassungen entstehen
git clone --quiet "$HIER" "$W/repo"
cd "$W/repo"
START=$(git rev-parse HEAD)
URALT=$(git rev-list --max-parents=0 "$START" | tail -1)      # der allererste Commit, da gab es den Übungs-Bot noch nicht
# In main stehen START, GUT und GUT2. Die drei schlechten Fassungen liegen auf eigenen Zweigen.
git checkout --quiet -B main "$START";   echo "probe" >> README.md;                          GUT=$(fassung_bauen "gute Fassung")
echo "probe 2" >> README.md;                                                                 GUT2=$(fassung_bauen "noch eine gute Fassung")
git checkout --quiet -b kaputt "$GUT";   echo "raise SystemExit('kaputt')" > run.py
echo "# andere Pakete" >> requirements.txt;                                                  KAPUTT=$(fassung_bauen "startet nicht")
git checkout --quiet -b rot "$GUT";      echo "raise SystemExit(1)" > tests/test_swing.py;   ROT=$(fassung_bauen "Test ist rot")
git checkout --quiet -b paket "$GUT";    echo "./gibt-es-nicht.whl" >> requirements.txt;     PAKET=$(fassung_bauen "Paket fehlt")
git checkout --quiet main
sudo git clone --quiet --bare "$W/repo" $BASIS/github.git
sudo chown -R tradebot:tradebot $BASIS/github.git
als git clone --quiet $BASIS/github.git $BASIS/trading212-bot
KLON_VORHER=$(als git -C $BASIS/trading212-bot rev-parse HEAD)
cd "$HIER"

schritt "Trading 212 nachstellen (HTTPS, eigene Zertifikatsstelle)"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=Probe" -keyout "$W/ca.key" -out "$W/ca.crt" 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=demo.trading212.com" -keyout "$W/t.key" -out "$W/t.csr" 2>/dev/null
openssl x509 -req -in "$W/t.csr" -CA "$W/ca.crt" -CAkey "$W/ca.key" -days 2 -extfile <(echo "subjectAltName=DNS:demo.trading212.com,DNS:ntfy.sh") -out "$W/t.crt" 2>/dev/null
sudo cp "$W/ca.crt" /usr/local/share/ca-certificates/probe.crt; sudo update-ca-certificates >/dev/null
BROKER=10.123.0.1                                   # nicht 127.0.0.1: Den eigenen Rechner darf der Bot auch bei „Netz weg“ noch fragen
sudo ip addr add $BROKER/32 dev lo; sudo ip addr add $NTFY/32 dev lo
printf '%s\n' "$BROKER demo.trading212.com live.trading212.com" "$NTFY ntfy.sh" | sudo tee -a /etc/hosts >/dev/null
sudo mkdir -p /etc/systemd/system/tradebot-uebung.service.d
printf '[Service]\nEnvironment=SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt\n' | sudo tee /etc/systemd/system/tradebot-uebung.service.d/probe.conf >/dev/null

schritt "pruefen, bevor es etwas gibt"
bot pruefen
darf_nicht "nicht eingerichtet" bot status
darf_nicht "nicht eingerichtet" bot starten

schritt "einrichten"
darf_nicht "gibt es nicht" bot einrichten 0123456789012345678901234567890123456789
darf_nicht "älter als dieses Skript" bot einrichten "$URALT"
darf_nicht "steht noch nicht in main" bot einrichten "$ROT"
bot einrichten "$START"
muss test "$(sudo find /tmp -maxdepth 1 -user tradebot | wc -l)" = 0           # die Tests haben hinter sich aufgeräumt
darf_nicht "gibt es schon" bot einrichten "$START"
muss test "$(fassung)" = "$START"
muss test "$(systemctl is-active tradebot-uebung || true)" = inactive
darf_nicht "Zugangsdaten fehlen" bot starten

schritt "Broker-Nachbau starten"
sudo "$PAKETE/aktuell/bin/python" "$HIER/server/probe_t212.py" "$W/t.crt" "$W/t.key" $BROKER >/tmp/t212.log 2>&1 &
for _ in $(seq 30); do curl -s -o /dev/null https://demo.trading212.com/api/v0/equity/account/info && break; sleep 1; done
muss test "$(curl -s -o /dev/null -w '%{http_code}' https://demo.trading212.com/api/v0/equity/account/info)" = 401

schritt "schluessel"
printf 'T212_ENVIRONMENT=live\nENABLE_LIVE_TRADING=true\nT212_API_KEY=probe\nT212_API_SECRET=probe\n' > "$W/echt.env"
printf 'T212_ENVIRONMENT=practice\r\nT212_API_KEY=probe\r\nT212_API_SECRET=probe-geheim\r\nPUSH_URL=https://ntfy.sh/%s\r\n' $THEMA > "$W/uebung.env"   # mit Windows-Zeilenenden
{ cat "$W/uebung.env"; echo "T212_ENVIRONMENT=live"; } > "$W/doppelt.env"      # die letzte Zeile würde gelten
{ cat "$W/uebung.env"; echo "DASHBOARD_HOST=0.0.0.0"; } > "$W/offen.env"
grep -v SECRET "$W/uebung.env" > "$W/halb.env"
darf_nicht "nicht T212_ENVIRONMENT=practice" bot schluessel < "$W/echt.env"
darf_nicht "T212_ENVIRONMENT muss genau einmal" bot schluessel < "$W/doppelt.env"
darf_nicht "T212_API_SECRET muss genau einmal" bot schluessel < "$W/halb.env"
darf_nicht "von außen erreichbar" bot schluessel < "$W/offen.env"
muss sudo test ! -e "$ZIEL/.env"
muss sudo test ! -e "$ZIEL/.env.probe"
bot schluessel < "$W/uebung.env"
bot schluessel < "$W/uebung.env"                    # neue Schlüssel: Die alten wandern in den Papierkorb
muss test "$(sudo stat -c '%a %U %G' "$ZIEL/.env")" = "600 tradebot tradebot"
muss test "$(im_korb)" = 1
muss test "$(sudo find $BASIS/papierkorb -type f -perm /077 | wc -l)" = 0      # auch dort liest sie nur der Benutzer des Bots

schritt "starten"
bot starten 2>&1 | tee "$W/start.txt"
muss grep -q "Umgebung: PRACTICE" "$W/start.txt"
muss grep -q "nur an EINER Stelle" "$W/start.txt"
sudo journalctl -u tradebot-uebung --no-pager -o cat > "$W/dienst.txt"
if grep -qE "probe-geheim|$THEMA" "$W/start.txt" "$W/dienst.txt" /tmp/t212.log; then echo "SCHLÜSSEL IM PROTOKOLL"; false; fi
if grep -q "Uhr des Rechners" "$W/dienst.txt"; then echo "FALSCHER ALARM ZUR UHR"; false; fi
muss test "$(ps -o user= -p "$(prozess)")" = tradebot
ss -Hltn 'sport = :8010' | tee "$W/port.txt"
muss grep -q "127.0.0.1:8010" "$W/port.txt"
muss test "$(wc -l < "$W/port.txt")" = 1
muss test "$(systemctl is-enabled tradebot-uebung)" = enabled
muss grep -q "GET /api/v0/equity" /tmp/t212.log

schritt "Status: Ein unlesbares Journal heißt nicht, dass der Bot steht"
mkdir -p "$W/blick/server" "$W/blick/data"
cp "$HIER/server/uebung_status.py" "$W/blick/server/"; echo "kein Journal" > "$W/blick/data/journal.db"
python3 "$W/blick/server/uebung_status.py" | tee "$W/blick.txt"                # Rückgabewert 0, sonst bricht die Probe hier ab
muss grep -q "gerade nicht lesbar" "$W/blick.txt"
bot pruefen | tee "$W/pruefen.txt"
muss grep -q "Python-Umgebungen" "$W/pruefen.txt"

schritt "Der Bot stirbt: Er muss von selbst wiederkommen"
ALT=$(prozess); sudo kill -9 "$ALT"; sleep 30
muss test "$(prozess)" != "$ALT"
muss test "$(prozess)" != 0
sleep 20; bot status | tee "$W/status.txt"
muss grep -q "Neustarts: 1" "$W/status.txt"

schritt "waechter: aus, bis ihn jemand einschaltet. Fehlt eine Datei, ändert sich nichts"
muss grep -q "Wächter: aus. Einschalten: waechter" "$W/status.txt"
mkdir "$W/allein"; cp "$HIER/server/uebungsbot.sh" "$HIER/server/waechter.py" "$W/allein/"
darf_nicht "fehlt neben diesem Skript" bash "$W/allein/uebungsbot.sh" waechter
bot waechter_weg
muss test ! -e /usr/local/sbin/uebungsbot-waechter
sudo mkdir -p /etc/systemd/system/tradebot-uebung-waechter.service.d
printf '[Service]\nEnvironment=GITHUB_ACTIONS=true PROBE_UHR=%s\n' $UHR | sudo tee /etc/systemd/system/tradebot-uebung-waechter.service.d/probe.conf >/dev/null
# Für ihn und für ntfy ist es 10 Uhr an einem der nächsten Handelstage. Er muss in der Zukunft liegen: „status“ fragt ohne verstellte Uhr, und für die wäre alles andere zu alt
TAG=$(env -C "$HIER" python3 -c 'from datetime import date, timedelta; from app.kalender import xetra_offen; print(next(t for t in (date.today() + timedelta(days=i) for i in range(2, 30)) if xetra_offen(t)))')
es_ist "$TAG 10:00"
sudo sh -c "python3 '$HIER/server/probe_ntfy.py' $W/t.crt $W/t.key $NTFY $UHR >/tmp/ntfy.log 2>&1 &"
for _ in $(seq 30); do ntfy stand 2>/dev/null && break; sleep 1; done
bot waechter 2>&1 | tee "$W/waechter.txt"
muss grep -q "Wächter: Der Alarm steht auf" "$W/waechter.txt"
muss test "$(alarm_in)" -ge 58
muss test "$(systemctl is-enabled tradebot-uebung-waechter.timer) $(systemctl is-active tradebot-uebung-waechter.timer)" = "enabled active"
muss test "$(stat -c '%a %U' /usr/local/sbin/uebungsbot-waechter /etc/systemd/system/tradebot-uebung-waechter.{service,timer} | sort -u)" = $'644 root\n755 root'

schritt "waechter: Der Bot ist tot. Genau ein Alarm, danach genau eine Entwarnung"
sudo systemctl stop tradebot-uebung                 # an uebungsbot.sh vorbei: Er soll laufen, tut es aber nicht
nachsehen; bot status 0 | tee "$W/status.txt"
muss grep -q "Wächter: KEIN LEBENSZEICHEN vom Bot. Der Alarm kommt" "$W/status.txt"
es_ist "$TAG 10:55"; muss test -z "$(handy)"
es_ist "$TAG 11:05"; muss test "$(handy)" = ALARM
nachsehen; es_ist "$TAG 14:00"; nachsehen; muss test "$(handy) $(alarm_in)" = "ALARM -"
bot starten 2>&1 | tee "$W/start.txt"               # er wacht gleich mit
muss grep -q "Wächter: Der Alarm steht auf" "$W/start.txt"
muss test "$(handy)" = "ALARM ENTWARNUNG"
if grep -qE "probe-geheim|$THEMA" "$W/start.txt" "$W/waechter.txt" "$W/status.txt"; then echo "SCHLÜSSEL IN DER AUSGABE"; false; fi
# Ab hier bleibt er an und sieht bei allem zu, was noch kommt: Fahrplan, Updates, stoppen. Klingeln darf davon nichts mehr

schritt "plan: Punkte zu festen Zeiten"
FAHRPLAN=/etc/tradebot-uebung-plan.csv
NOTIZEN=/var/lib/tradebot-uebung-plan/erledigt.csv
SPERRE=$ZIEL/data/order_unklar.json
in_minuten() { TZ=Europe/Berlin date -d "+$1 minutes" '+%Y-%m-%d %H:%M'; }
gesperrt() { echo "{\"gesperrt\": true, \"art\": \"etf\", \"ticker\": \"SXRVd_EQ\", \"grund\": \"$1\"}" | als tee "$SPERRE" >/dev/null; }
netz_zu() { systemctl show -p IPAddressDeny --value tradebot-uebung; }
anfragen() { grep -c "/api/v0/equity" /tmp/t212.log; }
darf_nicht "nicht lesbar" bot plan <<<"morgen;Einsatz 10"
darf_nicht "Kein Punkt liegt in der Zukunft" bot plan <<<"2026-01-05 18:10;Einsatz 10"
darf_nicht "erlaubt sind 10 bis 50" bot plan <<<"2028-01-05 18:10;Einsatz 100"
muss test ! -e $FAHRPLAN
muss test ! -e /etc/systemd/system/tradebot-uebung-plan.timer
gesperrt "In SXRVd_EQ wurden 0.1 Stück außerhalb des Bots verkauft."
bot plan <<<"$(in_minuten 2);Freigeben
$(in_minuten 90);Freigeben"
systemctl list-timers --all tradebot-uebung-plan.timer --no-pager
for _ in $(seq 40); do sudo test -e "$SPERRE" || break; sleep 5; done          # jetzt muss der Zeitgeber von selbst kommen
muss sudo test ! -e "$SPERRE"
sleep 2; cat $NOTIZEN
muss grep -q "Freigeben;.*;Kaufsperre nach dem Verkauf eines Menschen gelöst" $NOTIZEN
muss test "$(stat -c %U "/etc/systemd/system/tradebot-uebung-plan.timer" /usr/local/sbin/uebungsbot-plan | sort -u)" = root
bot status | tee "$W/status.txt"
muss grep -q "Fahrplan: 1 von 2 Punkten vorbei" "$W/status.txt"

schritt "plan: der Einsatz"
einsatz() { als env -C "$ZIEL" "$PAKETE/aktuell/bin/python" -c "from app.config import load_settings; print(load_settings()['etf_einsatz_pct'])"; }
muss test "$(einsatz)" = 50.0
als python3 -I -X utf8 /usr/local/sbin/uebungsbot-plan umstellen Einsatz 10 2027-01-08T18:10      # die echte Uhr zeigt vielleicht gerade Handelszeit
muss test "$(einsatz)" = 10.0
muss sudo grep -qx "2027-01-11;Einsatz 10;ja" "$ZIEL/data/stoerungen.csv"
muss test "$(sudo stat -c %U "$ZIEL/settings.local.json" "$ZIEL/data/stoerungen.csv" | sort -u)" = tradebot
darf_nicht "nicht als root" sudo python3 -I -X utf8 /usr/local/sbin/uebungsbot-plan umstellen Einsatz 50 2027-01-08T18:10

schritt "plan: die Störungen"
# Der Plan kommt hier von Hand an seinen Platz: Am Wochenende lehnt „plan“ Störungen ab. Und statt auf eine Order, die es nur zur
# Handelszeit gibt, wartet „Neustart“ auf eine Anfrage nach dem Depot.
sudo mkdir -p /etc/systemd/system/tradebot-uebung-plan.service.d
printf '[Service]\nEnvironment=GITHUB_ACTIONS=true PROBE_ORDER=equity/portfolio\n' | sudo tee /etc/systemd/system/tradebot-uebung-plan.service.d/probe.conf >/dev/null
sudo systemctl daemon-reload
jetzt_dran() {
  while grep -qF "$(in_minuten 0);$1" $NOTIZEN; do sleep 5; done                # derselbe Punkt zweimal in einer Minute wäre schon erledigt
  echo "$(in_minuten 0);$1" | sudo tee $FAHRPLAN; sudo systemctl start tradebot-uebung-plan.service || true; tail -1 $NOTIZEN
}
mensch_drueckt() { curl -fsS -X POST http://127.0.0.1:8010/api/$1; echo; }      # start, pause oder resume im Dashboard
jetzt_dran "Einsatz 50"                                                        # mitten im Handel lehnt er ab, sonst stellt er um. Beides zeigt: Der Wert kommt an
muss grep -Eq "Einsatz 50;.*(Einsatz neu: 50, gilt ab|Der Bot handelt gerade)" $NOTIZEN
ALT=$(prozess)
jetzt_dran Neustart
muss grep -q "Neustart;.*mitten in einer Order abgewürgt" $NOTIZEN
muss test "$(prozess)" != "$ALT"
muss test "$(prozess)" != 0
ALT=$(prozess); sudo systemctl start tradebot-uebung-plan.service              # derselbe Plan noch einmal: Es darf nichts passieren
muss test "$(prozess)" = "$ALT"
VORHER=$(anfragen); sleep 90; muss test "$(anfragen)" -gt "$VORHER"            # so lange Zeit ohne Anfrage gibt es sonst nicht
jetzt_dran "Netz weg 3" & STOERUNG=$!
sleep 15; muss test -n "$(netz_zu)"
VORHER=$(anfragen); sleep 90; muss test "$(anfragen)" = "$VORHER"              # beim Broker kommt nichts mehr an
wait $STOERUNG
muss grep -q "Netz weg 3;.*3 Minuten ohne Internet" $NOTIZEN
muss test -z "$(netz_zu)"
sleep 90; muss test "$(anfragen)" -gt "$VORHER"
jetzt_dran Kill-Switch
muss grep -q "Kill-Switch;.*Notverkauf" $NOTIZEN
bot status 0 | tee "$W/status.txt"
muss grep -q "Bot: STOPPED" "$W/status.txt"
darf_nicht "in diesem fehlt der Start" bot plan <<<"2028-01-05 18:10;Einsatz 10"       # sonst bliebe der Bot aus, und niemand merkte es
muss test ! -e /usr/local/sbin/uebungsbot-plan.neu
mensch_drueckt start; sleep 5; mensch_drueckt pause                            # ein Mensch greift ein: Dann drückt der Plan keinen Start mehr
jetzt_dran Start
muss grep -q "Start;.*GESCHEITERT: nicht gemacht" $NOTIZEN
bot status 0 | tee "$W/status.txt"
muss grep -q "Bot: PAUSED" "$W/status.txt"
mensch_drueckt resume
jetzt_dran Kill-Switch
sudo systemctl stop tradebot-uebung                                            # wie nach einem Stromausfall: Der Plan ist schneller da als der Bot
(sleep 20; sudo systemctl start tradebot-uebung) & SPAETER=$!
jetzt_dran Start
wait $SPAETER
muss grep -q "Start;.*Der Bot läuft wieder" $NOTIZEN
bot status 0 | tee "$W/status.txt"
muss grep -q "Bot: RUNNING" "$W/status.txt"
for _ in $(seq 60); do                                                         # bis zum ersten Durchlauf nach dem Neustart meldet der Lesezugang zu Recht: steht
  bot status 0 > "$W/status.txt"
  if grep -q "letzter Durchlauf: vor" "$W/status.txt"; then break; fi
  sleep 5
done
muss grep -q "letzter Durchlauf: vor" "$W/status.txt"

nachsehen; muss test "$(handy)" = "ALARM ENTWARNUNG"                            # Neustart, „Netz weg“, Kill-Switch und Pause: Der Wächter blieb still
muss test "$(alarm_in)" -ge 45                                                 # und passt wieder auf

schritt "lesezugang: ein eigener Schlüssel, der nur nachsehen darf"
[ -x /usr/sbin/sshd ] || { sudo apt-get update -qq; sudo apt-get install -y -qq openssh-server >/dev/null; }
sudo systemctl start ssh
mkdir -p ~/.ssh; chmod 700 ~/.ssh
for s in haupt lesen lesen2; do ssh-keygen -q -t ed25519 -N '' -C "$s" -f "$W/$s"; done
printf '# Rest aus PowerShell: \0s\0s\0h\0\n# falscher Umlaut: \374\n' >> ~/.ssh/authorized_keys      # Zeichen, die kein Text sind: Daran darf kein Schlüssel verloren gehen
printf '%s' "$(cat "$W/haupt.pub")" >> ~/.ssh/authorized_keys      # absichtlich ohne Zeilenumbruch am Ende: Der nächste Schlüssel darf nicht daran kleben
chmod 600 ~/.ssh/authorized_keys
SSH_WIE=(-o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new)
fern() { ssh -n -i "$W/$1" "${SSH_WIE[@]}" "$USER@127.0.0.1" "${@:2}"; }
muss test "$(fern haupt 'echo da')" = da
darf_nicht "kein öffentlicher" bot lesezugang < "$W/lesen"         # der private Schlüssel
darf_nicht "darf auf dem Server schon mehr" bot lesezugang < "$W/haupt.pub"
cp ~/.ssh/authorized_keys "$W/vorher.keys"
bot lesezugang < "$W/lesen.pub"
muss test "$(fern haupt 'echo da')" = da                           # der eigentliche Zugang geht noch
muss cmp <(head -c "$(stat -c %s "$W/vorher.keys")" ~/.ssh/authorized_keys) "$W/vorher.keys"       # alles andere steht Byte für Byte noch da
echo '{"ts": '"$(date +%s)"', "title": "Probe", "message": "Eigenkapital 4321.00 (Hoch 4800.00)"}' | als tee -a "$ZIEL/data/notifications.jsonl" >/dev/null
muss test "$(stat -c '%a %U %G' /usr/local/sbin/uebungsbot-lesen)" = "755 root root"
fern lesen | tee "$W/lesen.txt"
muss grep -q "Umgebung: PRACTICE" "$W/lesen.txt"
muss grep -q "Warnungen und Fehler im Log" "$W/lesen.txt"
muss grep -q "Dienst tradebot-uebung: active" "$W/lesen.txt"
muss grep -q "Eigenkapital –" "$W/lesen.txt"
muss grep -q "Fahrplan: " "$W/lesen.txt"
muss grep -q "Wächter: Der Alarm steht auf" "$W/lesen.txt"
if grep -qiE "probe-geheim|$THEMA|bargeld|4321|4800" "$W/lesen.txt"; then echo "SCHLÜSSEL ODER KONTOSTAND IM STATUS"; false; fi
fern lesen daten > "$W/lesen.tar"
tar -tf "$W/lesen.tar" | tee "$W/inhalt.txt"
muss grep -qx "journal.db" "$W/inhalt.txt"
if grep -qE "env|[.]log" "$W/inhalt.txt"; then echo "ZU VIEL IM PAKET"; false; fi
mkdir "$W/gelesen"; tar -xf "$W/lesen.tar" -C "$W/gelesen"
if grep -raqE "probe-geheim|$THEMA" "$W/gelesen"; then echo "SCHLÜSSEL IM PAKET"; false; fi
muss test "$(python3 -c "import sqlite3; print(sqlite3.connect('$W/gelesen/journal.db').execute('pragma integrity_check').fetchone()[0])")" = ok
ALT=$(prozess)
darf_nicht "darf nur nachsehen" fern lesen "sudo systemctl stop tradebot-uebung"
darf_nicht "darf nur nachsehen" fern lesen "status; id"
darf_nicht "darf nur nachsehen" fern lesen "cat $ZIEL/.env"
muss scp -q -i "$W/haupt" "${SSH_WIE[@]}" "$USER@127.0.0.1:/etc/hostname" "$W/kopie"          # mit dem normalen Schlüssel geht Kopieren
darf_nicht "Connection closed" scp -i "$W/lesen" "${SSH_WIE[@]}" "$USER@127.0.0.1:/etc/hostname" "$W/kopie2"      # den Grund zeigt scp nicht an
darf_nicht "Connection closed" scp -i "$W/lesen" "${SSH_WIE[@]}" "$W/kopie" "$USER@127.0.0.1:/tmp/untergeschoben"
muss test ! -e "$W/kopie2"
muss test ! -e /tmp/untergeschoben
muss test "$(prozess)" = "$ALT"
# Erst zeigen, dass derselbe Tunnel mit dem normalen Schlüssel geht. Sonst wäre der nächste Schritt auch bei einem Tippfehler grün
tunnel() { ssh -n -N -i "$W/$1" "${SSH_WIE[@]}" -L 9999:127.0.0.1:8010 "$USER@127.0.0.1" >/dev/null 2>&1 & TUNNEL=$!; sleep 3; }
durch_den_tunnel() { curl -s -o /dev/null --max-time 5 http://127.0.0.1:9999/api/status; }
tunnel haupt; muss durch_den_tunnel
kill $TUNNEL; wait $TUNNEL 2>/dev/null || true
tunnel lesen; if durch_den_tunnel; then echo "DER TUNNEL GEHT"; false; fi
kill $TUNNEL 2>/dev/null || true; wait $TUNNEL 2>/dev/null || true
bot lesezugang < "$W/lesen2.pub"                                   # ein neuer Schlüssel ersetzt den alten
muss test "$(grep -c uebungsbot-lesen ~/.ssh/authorized_keys)" = 1
darf_nicht "Permission denied" fern lesen status
fern lesen2 status >/dev/null
bot lesezugang_weg
darf_nicht "Permission denied" fern lesen2 status
muss test "$(fern haupt 'echo da')" = da
muss test ! -e /usr/local/sbin/uebungsbot-lesen
muss cmp ~/.ssh/authorized_keys <(cat "$W/vorher.keys"; echo)      # wieder genau wie vorher, nur mit Zeilenumbruch am Ende
cp ~/.ssh/authorized_keys "$W/sichern.keys"
echo "restrict,command=\"/usr/local/sbin/uebungsbot-lesen\" $(cat "$W/lesen.pub")" > ~/.ssh/authorized_keys   # nur noch der Lesezugang steht darin
darf_nicht "kein Schlüssel für die normale Anmeldung" bot lesezugang_weg
cp "$W/sichern.keys" ~/.ssh/authorized_keys

schritt "plan_weg: mitten in „Netz weg“. Der Bot muss sofort wieder ins Internet dürfen"
(jetzt_dran "Netz weg 9" || true) & STOERUNG=$!
sleep 15; muss test -n "$(netz_zu)"
bot plan_weg
wait $STOERUNG
muss test -z "$(netz_zu)"
for rest in $FAHRPLAN /etc/systemd/system/tradebot-uebung-plan.timer /etc/systemd/system/tradebot-uebung-plan.service /usr/local/sbin/uebungsbot-plan; do muss test ! -e $rest; done
muss grep -q "Netz weg 9;.*begonnen" $NOTIZEN       # die Notizen bleiben

export PROBE_TESTS="test_engine_paths test_swing"   # ab hier reichen die kurzen Tests
schritt "aktualisieren: gute Fassung"
ANFANG=$(aktuell)
bot aktualisieren "$GUT"
muss test "$(fassung)" = "$GUT"
muss test "$(aktuell)" = "$ANFANG"                  # gleiche requirements.txt, gleiche Umgebung

schritt "aktualisieren: nicht gemergt, Paket fehlt, Test rot. Der laufende Bot darf davon nichts merken"
ALT=$(prozess)
darf_nicht "steht noch nicht in main" bot aktualisieren "$ROT"
darf_nicht "ließen sich nicht holen" bot aktualisieren "$PAKET" ungemergt
darf_nicht "ist rot" bot aktualisieren "$ROT" ungemergt
muss test "$(prozess)" = "$ALT"
muss test "$(fassung)" = "$GUT"
muss test "$(aktuell)" = "$ANFANG"

schritt "aktualisieren: Fassung startet nicht. Es muss zurück zur alten gehen, auch zu ihren Paketen"
darf_nicht "Zurückgenommen" bot aktualisieren "$KAPUTT" ungemergt
muss test "$(fassung)" = "$GUT"
muss test "$(aktuell)" = "$ANFANG"
muss systemctl is-active --quiet tradebot-uebung
muss sudo test ! -e $BASIS/uebungsbot-pruefung

schritt "aktualisieren: Die Verbindung reißt mitten im Umschalten ab. Der Bot muss trotzdem wieder laufen"
bot aktualisieren "$GUT2" 2>&1 | {
  sed '/test_swing grün/q'                          # danach liest niemand mehr mit, wie nach einem Abbruch von SSH
  while systemctl is-active --quiet tradebot-uebung; do sleep 0.02; done      # kurz genug, dass die Verbindung vor dem Umschalten weg ist
  pkill -HUP -f 'uebungsbot.sh aktualisieren'
}
muss test "$(fassung)" = "$GUT2"
muss systemctl is-active --quiet tradebot-uebung
bot status
nachsehen; muss test "$(handy)" = "ALARM ENTWARNUNG"  # Auch von den Updates merkt das Handy nichts, ob sie klappen oder nicht
muss test "$(alarm_in)" -ge 45

schritt "waechter_weg: Danach kommt kein Alarm mehr. Macht ntfy gerade nicht mit, steht das da, und der zweite Versuch nimmt ihn zurück"
ntfy "stoerung?art=503"; bot waechter_weg 2>&1 | tee "$W/waechter.txt"; ntfy stoerung
muss grep -q "ACHTUNG: Der Alarm ließ sich nicht absagen" "$W/waechter.txt"
muss test "$(alarm_in)" -gt 0
muss test ! -e /usr/local/sbin/uebungsbot-waechter
bot waechter; bot waechter_weg
muss test "$(handy) $(alarm_in)" = "ALARM ENTWARNUNG -"
for rest in /usr/local/sbin/uebungsbot-waechter /etc/systemd/system/tradebot-uebung-waechter.{service,timer} /var/lib/tradebot-uebung-waechter; do muss test ! -e $rest; done
bot waechter

schritt "Handschrift im Ordner: nicht überschreiben"
echo "von Hand" | als tee -a "$ZIEL/watchlist.json" >/dev/null
darf_nicht "von Hand geändert" bot aktualisieren "$START"
als git -C "$ZIEL" checkout --quiet -- watchlist.json

schritt "stoppen: Der Bot beendet sich selbst und wird nicht abgewürgt"
bot stoppen 2>&1 | tee "$W/stoppen.txt"
muss grep -q "Wächter: Kein Alarm gestellt, denn der Bot ist mit Absicht aus" "$W/stoppen.txt"
muss test "$(alarm_in)" = -
muss test "$(systemctl is-active tradebot-uebung || true)" = inactive
muss test "$(systemctl is-enabled tradebot-uebung || true)" = disabled
sudo journalctl -u tradebot-uebung -n 30 --no-pager -o cat | tee "$W/ende.txt"
muss grep -q "keine Order unterwegs" "$W/ende.txt"

schritt "einspielen: data/ vom PC übernehmen"
marke() { sudo python3 -c "import sqlite3; print(sqlite3.connect('$ZIEL/data/journal.db').execute(\"select count(*) from sqlite_master where name = 'marke'\").fetchone()[0])"; }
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
muss test "$(im_korb)" = 4
bot starten >/dev/null
muss test "$(marke)" = 1
bot stoppen

schritt "Jemand trägt echtes Geld ein: Der Dienst darf nicht starten"
als cp "$ZIEL/.env" "$ZIEL/.env.gut"
sudo install -m 600 -o tradebot -g tradebot "$W/echt.env" "$ZIEL/.env"
darf_nicht "nicht practice" bot starten
muss test "$(systemctl is-active tradebot-uebung || true)" != active
muss test "$(systemctl is-enabled tradebot-uebung || true)" = disabled
als mv "$ZIEL/.env.gut" "$ZIEL/.env"

schritt "entfernen: nichts geht verloren, der vorhandene Klon bleibt unberührt"
bot plan <<<"$(in_minuten 90);Freigeben"
bot entfernen
muss test ! -e $FAHRPLAN                            # ohne Bot kein Fahrplan und kein Wächter
muss test ! -e /usr/local/sbin/uebungsbot-waechter
muss test "$(handy) $(alarm_in)" = "ALARM ENTWARNUNG -"
muss sudo test ! -e "$ZIEL"
muss test "$(im_korb)" = 5
muss test "$(als git -C $BASIS/trading212-bot rev-parse HEAD)" = "$KLON_VORHER"
muss test -z "$(als git -C $BASIS/trading212-bot status --porcelain)"
darf_nicht "nicht eingerichtet" bot status

schritt "noch einmal einrichten: Klon und Pakete sind schon da"
bot einrichten "$GUT2"
muss test "$(fassung)" = "$GUT2"
muss sudo test ! -e "$ZIEL/data/journal.db"         # fängt bei null an, das alte Journal liegt im Papierkorb
bot entfernen

echo; echo "PROBE BESTANDEN"
