#!/bin/bash
# Generalprobe für server/echtbot.sh: stellt den Server nach und spielt jeden Befehl durch, auch jeden, der scheitern muss.
# Läuft nur auf GitHub-Rechnern (.github/workflows/server-probe.yml). Die sind wie der Server (Ubuntu 24.04, systemd) und werden danach
# gelöscht. Kein echter Schlüssel, kein echtes Konto: demo.trading212.com und live.trading212.com zeigen hier auf den Nachbau aus den Tests.
# Auch ntfy.sh ist ein Nachbau (probe_ntfy.py). Für ihn und für den Wächter lässt sich die Uhr verstellen: So vergeht eine Nacht in Sekunden.
#
#   bash server/probe_echt.sh            alle Fälle
#   bash server/probe_echt.sh NAME ...   nur diese Fälle, zum Nacharbeiten
#   bash server/probe_echt.sh fehler     nimmt dem Skript eine Kontrolle nach der anderen weg und zeigt, dass die Probe jede vermisst
#   bash server/probe_echt.sh fall NAME  ein einzelner Fall. Der Server muss schon nachgestellt sein
#
# Jeder Fall ist eine Funktion p_… und fängt bei null an (grund). Deshalb stört keiner den nächsten, und jeder läuft auch allein.
set -Eeuo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "Nur für GitHub-Rechner: Das Skript verändert das System."; exit 1; }
trap 'echo "GESCHEITERT in Zeile $LINENO"' ERR

HIER=$(readlink -f "$(dirname "${BASH_SOURCE[0]}")/..")
PROBE=$HIER/server/probe_echt.sh
W=/tmp/probe-echt                                   # Zertifikate, Fassungen und Merkzettel der Probe
BASIS=/opt/tradebot-echt
ZIEL=$BASIS/bot
ETC=/etc/tradebot-echt
DIENSTDATEI=/etc/systemd/system/tradebot-echt.service
UEBUNG=/opt/tradebot/uebungsbot
ALT=/opt/tradebot/trading212-bot
BROKER=10.123.0.1                                   # hier antwortet der Nachbau von Trading 212
NTFY=10.123.0.2                                     # und hier der von ntfy.sh
UHR=/opt/probe/uhr                                  # um so viele Sekunden geht die Uhr von ntfy und vom Wächter vor
THEMA=geheimes-thema-4711                           # so geheim wie ein Passwort
BOERSE=/opt/probe/boerse                            # hier steht, ob die Börse offen ist (siehe probe_boerse.py)
JA=DILARA-HAT-JA-GESAGT
MAC=MAC-SCHLUESSEL-GELOESCHT
MEINE=ALLES-DAVON-GEHOERT-MIR
ECHTBOT=$HIER/server/echtbot.sh
EINBAU=${EINBAU:-}                                  # nur bei „fehler“: Diese Datei liegt verändert in $W/fehler
if [ "$EINBAU" = echtbot.sh ]; then ECHTBOT=$W/fehler/echtbot.sh; fi
KURZ=(GITHUB_ACTIONS=true PROBE_WARTEN=60 PROBE_TESTS=test_swing PROBE_UHR=$UHR)      # der Nachbau antwortet sofort, da reicht eine Minute
SSH_WIE=(-o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new)
ZUGANG='T212_ENVIRONMENT=live
ENABLE_LIVE_TRADING=true
T212_API_KEY=echt-name
T212_API_SECRET=echt-geheim'
if [ -f $W/merkzettel ]; then . $W/merkzettel; fi   # Fassungen, Passwort des Dashboards, Prozess des Übungs-Bots
# Was in keiner Ausgabe stehen darf: Schlüssel, das Passwort, der Kontostand (5000) und die Stückzahlen, mit denen die Fälle arbeiten
GEHEIM="echt-geheim|echt-name|uebung-geheim|$THEMA|${PASSWORT:-echt-geheim}"
VERBOTEN="$GEHEIM|(^|[^0-9.,])(5000|2[.,]37|3[.,]71|6[.,]13|6[.,]08|0[.,]4166[0-9]*|0[.,]2125[0-9]*)([^0-9]|$)"

schritt() { echo; echo "=== $(date +%H:%M:%S) $*"; }
bot()     { sudo env "${KURZ[@]}" bash "$ECHTBOT" "$@"; }
als()     { sudo -H -u "$1" "${@:2}"; }
muss()    { "$@" || { echo "FEHLT: $*"; return 1; }; }
sauber()  { if grep -qE "$VERBOTEN" <<<"$1"; then echo "$1"; echo "GEHEIM: In dieser Ausgabe steht ein Schlüssel, der Kontostand oder eine Stückzahl"; return 1; fi; }
zeigt() {                                           # zeigt "Text" befehl ...: Das muss klappen, und der Text muss dastehen
  local text=$1 aus; shift
  aus=$("$@" 2>&1) || { echo "$aus"; echo "HÄTTE KLAPPEN MÜSSEN: $*"; return 1; }
  sauber "$aus" || return 1
  grep -qF -- "$text" <<<"$aus" || { echo "$aus"; echo "FALSCHE AUSGABE, erwartet: $text"; return 1; }
  echo "$aus"
}
darf_nicht() {                                      # darf_nicht "Text" befehl ...: Das muss scheitern, und zwar aus diesem Grund
  local text=$1 aus; shift
  if aus=$("$@" 2>&1); then echo "$aus"; echo "HÄTTE SCHEITERN MÜSSEN: $*"; return 1; fi
  sauber "$aus" || return 1
  grep -qF -- "$text" <<<"$aus" || { echo "$aus"; echo "FALSCHER GRUND, erwartet: $text"; return 1; }
  echo "abgelehnt wie gewollt: $text"
}
warten_bis() {                                      # warten_bis SEKUNDEN befehl ...
  local ende=$((SECONDS + $1)); shift
  until "$@" >/dev/null 2>&1; do
    if (( SECONDS > ende )); then echo "VERGEBLICH GEWARTET: $*"; return 1; fi
    sleep 0.2
  done
}
status_sagt() { [[ $(bot status 2>&1 || true) == *"$1"* ]]; }
prozess()  { systemctl show -p MainPID --value "${1:-tradebot-echt}"; }
zustand()  { echo "$(systemctl is-active tradebot-echt || true) $(systemctl is-enabled tradebot-echt 2>/dev/null || true)"; }
fassung()  { sudo git -C $ZIEL rev-parse HEAD; }
stufe()    { sudo grep -o '"etf_echtgeld": [a-z]*' $ZIEL/settings.local.json | cut -d' ' -f2; }       # true = scharf
steuern()  { curl -fsS "http://127.0.0.1:8099/$1" && echo; }                                        # siehe probe_t212.py
im_depot() { steuern depot | python3 -c 'import json, sys; print(*(f"{t} {q:g}" for t, q in sorted(json.load(sys.stdin)["depot"].items())))'; }
orders()   { steuern depot | python3 -c "import json, sys; print(json.load(sys.stdin)['$1'])"; }     # „orders“ = alle, die kamen, „offen“ = noch nicht ausgeführt
anfragen() { grep -c "^$1 " /tmp/t212.log || true; }                                                # demo oder live
boerse()   { echo "$1" | sudo tee $BOERSE/stand >/dev/null; }                                       # auf oder zu, gilt sofort
fern()     { ssh -n -i "$W/$1" "${SSH_WIE[@]}" "$USER@127.0.0.1" "${@:2}"; }
lauscht()  { [ -n "$(ss -Hltn "sport = :8011")" ]; }
# Für den Wächter:
ntfy()     { curl -fsS "http://127.0.0.1:8098/$1" && echo; }                                        # siehe probe_ntfy.py
handy()    { ntfy handy; }                                                                          # was geklingelt hat: ALARM, FEHLER, ENTWARNUNG
alarm_in() { ntfy "alarm?bot=echt"; }                                                               # Minuten, bis er klingelt. „-“ = keiner gestellt
es_ist()   { echo $(($(date -d "TZ=\"Europe/Berlin\" $1" +%s) - $(date +%s))) | sudo tee $UHR.neu >/dev/null; sudo mv $UHR.neu $UHR; }      # $1 = deutsche Zeit, zum Beispiel „2027-01-05 10:00“
ruhe()     { muss test -z "$(handy)"; muss test "$(alarm_in)" -ge 58; }                             # nichts hat geklingelt, und der Alarm steht wieder auf einer Stunde
nachsehen() { sudo systemctl restart tradebot-echt-waechter.service 2>/dev/null || true; }          # so, als hätte ihn der Zeitgeber geweckt
zeitraffer() { local um; for um in "$@"; do es_ist "$um"; nachsehen; echo "$um: Alarm in $(alarm_in) Minuten, auf dem Handy: $(handy)"; done; }

# ---------------------------------------------------------------- Der Server
aufbauen() {
  schritt "Server nachstellen: Benutzer, GitHub, Trading 212"
  mkdir -p $W
  sudo useradd --system --home-dir /opt/tradebot --create-home --shell /usr/sbin/nologin tradebot
  sudo chmod 750 /opt/tradebot
  git config --global user.name Probe; git config --global user.email probe@example.invalid
  git clone --quiet "$HIER" $W/repo
  cd $W/repo
  local kopf uralt start gut rot kaputt paket sechs neu zweig
  kopf=$(git rev-parse HEAD)
  uralt=$(git rev-list --max-parents=0 "$kopf" | tail -1)                          # der allererste Commit, da gab es das Skript noch nicht
  git checkout --quiet -B main "$kopf"
  fassung_bauen() { git add -A; git commit --quiet -m "$1"; git rev-parse HEAD; }
  von_start() { git checkout --quiet "$start" -- .; }                              # jede Fassung ändert nur eine Sache
  sed -i 's/"poll_interval_seconds": 60/"poll_interval_seconds": 10/' settings.json;        start=$(fassung_bauen "Probe: Durchlauf alle 10 s")
  sed -i '3i# Diese Zeile kam mit der neuen Fassung' server/echtbot.sh
  echo "# auch diese" >> server/tradebot-echt-waechter.timer;                               gut=$(fassung_bauen "nur am Skript geändert")
  von_start; echo "raise SystemExit(1)" > tests/test_swing.py;                              rot=$(fassung_bauen "Test ist rot")
  von_start; echo "raise SystemExit('kaputt')" > run.py; echo "# neu" >> requirements.txt;  kaputt=$(fassung_bauen "startet nicht, mit anderen Paketen")
  von_start; echo "gibt-es-nicht-probe==1.0" >> requirements.txt;                           paket=$(fassung_bauen "Paket fehlt")
  von_start; echo "" >> watchlist.json;                                                     sechs=$(fassung_bauen "lief nur 6 Tage")
  von_start; echo "# neu" >> app/main.py;                                                   neu=$(fassung_bauen "lief noch nie")
  git checkout --quiet -b zweig "$start"; echo "zweig" >> README.md;                        zweig=$(fassung_bauen "nicht gemergt")
  git checkout --quiet main; cd /
  printf '%s\n' "URALT=$uralt" "START=$start" "GUT=$gut" "ROT=$rot" "KAPUTT=$kaputt" "PAKET=$paket" "SECHS=$sechs" "NEU=$neu" "ZWEIG=$zweig" > $W/merkzettel
  . $W/merkzettel
  sudo mkdir -p /opt/probe
  sudo git clone --quiet --bare $W/repo /opt/probe/github.git                      # „GitHub“ für den echten Bot
  # file:// statt des bloßen Pfads: So holt git die Dateien wie über das Netz. Sonst teilten sich die Klone ihre Dateien, samt Besitzer
  sudo git config --system url."file:///opt/probe/github.git".insteadOf "$(sed -n 's/^GITHUB=//p' "$HIER/server/echtbot.sh")"
  sudo git clone --quiet --bare $W/repo /opt/tradebot/github.git                   # und für den Übungs-Bot
  sudo chown -R tradebot: /opt/tradebot/github.git
  als tradebot git clone --quiet /opt/tradebot/github.git $ALT

  openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=Probe" -keyout $W/ca.key -out $W/ca.crt 2>/dev/null
  openssl req -newkey rsa:2048 -nodes -subj "/CN=trading212.com" -keyout $W/t.key -out $W/t.csr 2>/dev/null
  openssl x509 -req -in $W/t.csr -CA $W/ca.crt -CAkey $W/ca.key -days 2 -extfile <(echo "subjectAltName=DNS:demo.trading212.com,DNS:live.trading212.com,DNS:ntfy.sh") -out $W/t.crt 2>/dev/null
  sudo cp $W/ca.crt /usr/local/share/ca-certificates/probe.crt; sudo update-ca-certificates >/dev/null
  sudo ip addr add $BROKER/32 dev lo
  sudo ip addr add $NTFY/32 dev lo
  printf '%s\n' "$BROKER demo.trading212.com live.trading212.com" "$NTFY ntfy.sh" | sudo tee -a /etc/hosts >/dev/null
  echo "SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt" | sudo tee -a /etc/environment >/dev/null      # für die Helfer von echtbot.sh
  local dienst
  for dienst in tradebot-uebung tradebot-echt; do
    sudo mkdir -p /etc/systemd/system/$dienst.service.d
    printf '[Service]\nEnvironment=SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt\n' | sudo tee /etc/systemd/system/$dienst.service.d/probe.conf >/dev/null
  done
  sudo install -D -m 644 "$HIER/server/probe_boerse.py" $BOERSE/sitecustomize.py; boerse zu
  # Der echte Bot bekommt die Börse zum Üben. Und hängt er, soll die Probe nicht 90 s auf sein Ende warten
  printf '%s\n' "Environment=PYTHONPATH=$BOERSE" "TimeoutStopSec=15" | sudo tee -a /etc/systemd/system/tradebot-echt.service.d/probe.conf >/dev/null
  sudo mkdir -p /etc/systemd/system/tradebot-echt-waechter.service.d
  printf '[Service]\nEnvironment=GITHUB_ACTIONS=true PROBE_UHR=%s\n' $UHR | sudo tee /etc/systemd/system/tradebot-echt-waechter.service.d/probe.conf >/dev/null
  echo 0 | sudo tee $UHR >/dev/null
  sudo sh -c "python3 '$HIER/server/probe_ntfy.py' $W/t.crt $W/t.key $NTFY $UHR >/tmp/ntfy.log 2>&1 &"
  warten_bis 20 ntfy stand

  schritt "SSH einschalten"
  [ -x /usr/sbin/sshd ] || { sudo apt-get update -qq; sudo apt-get install -y -qq openssh-server >/dev/null; }
  sudo systemctl start ssh
  mkdir -p ~/.ssh; chmod 700 ~/.ssh
  local name
  for name in haupt lesen; do ssh-keygen -q -t ed25519 -N '' -C "$name" -f $W/$name; done
  cat $W/haupt.pub >> ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys
  muss test "$(fern haupt 'echo da')" = da

  schritt "Der Übungs-Bot läuft schon, eingerichtet mit seinem eigenen Skript"
  darf_nicht "hat diese Fassung niemand geprobt" bot einrichten "$START"          # ohne ihn geht nichts
  local uebungsbot=(env PROBE_TESTS=test_swing PROBE_WARTEN=60 bash "$HIER/server/uebungsbot.sh")
  "${uebungsbot[@]}" einrichten "$START"
  als tradebot ln -s "$(sudo readlink -f $UEBUNG-pakete/aktuell)" "$UEBUNG-pakete/$(git -C $W/repo show "$KAPUTT:requirements.txt" | sha256sum | cut -c1-12)"
  sudo sh -c "'$UEBUNG-pakete/aktuell/bin/python' '$HIER/server/probe_t212.py' $W/t.crt $W/t.key $BROKER zwei >/tmp/t212.log 2>&1 &"
  warten_bis 60 steuern depot
  warten_bis 60 curl -s -o /dev/null https://live.trading212.com/
  muss test "$(curl -s -o /dev/null -w '%{http_code}' https://live.trading212.com/api/v0/equity/account/info)" = 401
  "${uebungsbot[@]}" schluessel <<<'T212_ENVIRONMENT=practice
T212_API_KEY=uebung-name
T212_API_SECRET=uebung-geheim'
  "${uebungsbot[@]}" starten
  echo "UEBUNG_PID=$(prozess tradebot-uebung)" >> $W/merkzettel; . $W/merkzettel
  uebung_summe > $W/uebung.vorher
}

uebung_summe() { als tradebot sh -c "cd $UEBUNG && git rev-parse HEAD && git status --porcelain && sha256sum .env settings.local.json && stat -c '%a %U %n' . .env data"; }

vergangenheit() {                                   # so, als liefe der Übungs-Bot schon seit Wochen, erst mit anderen Fassungen
  local log kennung ordner vorher nichts=0000000000000000000000000000000000000000
  vor() { echo $(($(date +%s) - $1 * 3600)); }      # $1 = Stunden
  log=$(als tradebot git -C $UEBUNG rev-parse --path-format=absolute --git-path logs/HEAD)
  muss test "$(als tradebot git -C $UEBUNG reflog show --format=%H HEAD | head -1)" = "$START"      # git schreibt dort von selbst mit
  eintrag() { printf '%s %s Probe <probe@example.invalid> %s +0000\tProbe\n' "$1" "$2" "$(vor "$3")"; }
  { eintrag $nichts "$KAPUTT" 972                   # vor 40,5 Tagen
    eintrag "$KAPUTT" "$PAKET" 732                  # vor 30,5
    eintrag "$PAKET" "$SECHS" 396                   # vor 16,5: Die Fassung lag 8 Tage da, aber an zweien davon war der Bot aus
    eintrag "$SECHS" "$KAPUTT" 204                  # vor 8,5
    eintrag "$KAPUTT" "$START" 180; } |             # vor 7,5: Das sind genau 7 Tage
    als tradebot tee "$log" >/dev/null
  # Sein Protokoll aus dieser Zeit: jeden Tag zwei Antworten auf die Frage nach dem Depot, nur vor 10 und vor 11 Tagen kam bloß ein Fehler
  [ -x /usr/lib/systemd/systemd-journal-remote ] || { sudo apt-get update -qq; sudo apt-get install -y -qq systemd-journal-remote >/dev/null; }
  kennung=$(cat /etc/machine-id); ordner=/var/log/journal/$kennung; sudo mkdir -p "$ordner"
  python3 - "$(vor 0)" <<'EOF' | sudo /usr/lib/systemd/systemd-journal-remote --output="$ordner/probe.journal" -
import sys
jetzt = int(sys.argv[1])
for nr, (tag, sekunde) in enumerate((t, s) for t in range(40, 0, -1) for s in (0, 1)):
    print(f"__REALTIME_TIMESTAMP={(jetzt - tag * 86400 + sekunde) * 1000000}\n__MONOTONIC_TIMESTAMP={(nr + 1) * 1000000}\n_BOOT_ID={'ab' * 16}\nPRIORITY=6\n"
          "_SYSTEMD_UNIT=tradebot-uebung.service\nSYSLOG_IDENTIFIER=python\n"
          'MESSAGE=[INFO] httpx: HTTP Request: GET https://demo.trading212.com/api/v0/equity/portfolio "HTTP/1.1 ' + ("401 Unauthorized" if tag in (10, 11) else "200 OK") + '"\n')
EOF
  muss test "$(sudo journalctl -u tradebot-uebung -g 'equity/portfolio "HTTP/1.1 200' -o short-iso --no-pager -q | wc -l)" = 76
}

# ---------------------------------------------------------------- Einrichten, und der Zustand, bei dem jeder Fall anfängt
einrichten() {                                      # $1 = Tests, die dabei laufen. Leer = alle, wie auf dem echten Server
  schritt "Vor dem Einrichten: Jeder Befehl sagt, dass noch nichts da ist"
  zeigt "Echter Bot: nicht eingerichtet" bot pruefen
  local befehl
  for befehl in status starten schluessel meine_stuecke "scharf 10 $JA $MAC" entschaerfen alles_verkaufen "grenze 10 $JA" "aktualisieren $GUT" entfernen; do
    darf_nicht "nicht eingerichtet" bot $befehl
  done
  darf_nicht "nicht eingerichtet" env SSH_ORIGINAL_COMMAND=status-echt bash "$HIER/server/nur_lesen.sh"
  zeigt "Der echte Bot ist aus" bot stoppen         # anhalten geht immer, auch wenn nichts da ist
  zeigt "Den echten Bot auf dem Server einrichten" bot
  darf_nicht "NICHTS getan. Im Notfall: sudo echtbot alles_verkaufen" bot unsinn
  darf_nicht "nicht eingerichtet" bot alles-verkaufen
  darf_nicht "Aufruf: einrichten COMMIT" bot einrichten

  schritt "einrichten: nur eine Fassung, die in main steht und 7 Tage beim Übungs-Bot lief"
  darf_nicht "gibt es nicht" bot einrichten 0123456789012345678901234567890123456789
  darf_nicht "COMMIT ist die Nummer einer Fassung" bot einrichten main
  darf_nicht "steht nicht in main" bot einrichten "$ZWEIG"
  darf_nicht "ist älter als dieses Skript" bot einrichten "$URALT"
  darf_nicht "lief der Übungs-Bot erst an 0 Tagen" bot einrichten "$START"
  sudo journalctl -u tradebot-uebung -o cat --no-pager > $W/uebung.log
  muss grep -q 'equity/portfolio "HTTP/1.0 200' $W/uebung.log                      # so schreibt er es ins Protokoll. Der Nachbau spricht nur HTTP/1.0, deshalb zählt heute nicht
  vergangenheit
  zeigt "Mit diesem Handelscode lief er bisher an 7 Tagen" bot pruefen             # so lässt sich das Tage vorher ansehen
  zeigt "lief beim Übungs-Bot an 7 Tagen" sudo env GITHUB_ACTIONS=true PROBE_TESTS="$1" bash "$ECHTBOT" einrichten "$START"
  darf_nicht "gibt es schon" bot einrichten "$START"
  muss test "$(fassung) $(zustand) $(stufe)" = "$START inactive disabled false"
  darf_nicht "Zugangsdaten fehlen" bot starten
  darf_nicht "Zugangsdaten fehlen" bot meine_stuecke
  zeigt "Eingetragen" bot schluessel <<<"$ZUGANG"
  zeigt "Übungs-Bot: ${START:0:7}" bot pruefen

  sudo install -d -m 700 $W/gut                     # dahin kehrt jeder Fall zurück
  sudo cp -a $ETC $W/gut/etc
  sudo cp -a $ZIEL/settings.local.json $W/gut/
  sudo readlink $BASIS/pakete/aktuell | sudo tee $W/gut/pakete >/dev/null
  echo "PASSWORT=$(sudo sed -n 's/^DASHBOARD_PASSWORD=//p' $ETC/dashboard.env)" >> $W/merkzettel; . $W/merkzettel
}

grund() {                                           # eingerichtet, Dienst aus, leeres Journal, leeres Depot, Börse zu
  sudo chattr -i $ZIEL/settings.local.json $DIENSTDATEI 2>/dev/null || true
  sudo systemctl disable --quiet --now tradebot-echt 2>/dev/null || true
  sudo systemctl reset-failed tradebot-echt 2>/dev/null || true
  sudo systemctl disable --quiet --now tradebot-echt-waechter.timer 2>/dev/null || true
  sudo systemctl stop tradebot-echt-waechter.service 2>/dev/null || true
  sudo rm -rf /etc/systemd/system/tradebot-echt-waechter.{service,timer} /var/lib/tradebot-echt-waechter
  sudo rm -f $BASIS/klon/.git/worktrees/bot/index.lock
  sudo sh -c "umask 027; git -C $ZIEL checkout --quiet --force --detach $START"
  sudo chmod g-w $BASIS $BASIS/pakete $ZIEL/server $ZIEL/app/etf_modus.py      # falls p_kontrolle mittendrin gescheitert ist,
  als tradebot git -C $UEBUNG checkout --quiet -- app                          # oder p_fassung
  sudo rm -f $ZIEL/.env $ALT/.env
  sudo find $ZIEL/data -mindepth 1 -delete
  sudo rm -rf $ETC; sudo cp -a $W/gut/etc $ETC
  sudo cp -a $W/gut/settings.local.json $ZIEL/settings.local.json
  sudo ln -sfn "$(sudo cat $W/gut/pakete)" $BASIS/pakete/aktuell
  if [ -n "$EINBAU" ] && [ "$EINBAU" != echtbot.sh ]; then sudo cp "$W/fehler/$EINBAU" "$ZIEL/server/$EINBAU"; fi
  sudo install -m 644 $ZIEL/server/tradebot-echt.service $DIENSTDATEI; sudo systemctl daemon-reload
  steuern neu >/dev/null; boerse zu
  echo 0 | sudo tee $UHR >/dev/null; ntfy neu >/dev/null
}
mit_ntfy() {                                        # dasselbe, aber es ist $1, und die Meldungen kommen aufs Handy
  grund; es_ist "$1"
  echo "PUSH_URL=https://ntfy.sh/$THEMA" | sudo tee -a $ETC/schluessel.env >/dev/null
}
starten()      { bot starten >$W/starten.txt 2>&1 || { cat $W/starten.txt; echo "HÄTTE KLAPPEN MÜSSEN: starten"; return 1; }; }
laufen()       { grund; starten; }                  # Stufe 1
scharf_gehen() { zeigt "SCHARF: Der Bot handelt ab jetzt" bot scharf "${1:-10}" $JA $MAC; }
bestand() {                                         # dem Bot gehören 2,37 Stück, einem Menschen 3,71 desselben ETF und 6,13 von etwas anderem. So krumm, damit sie
                                                    # nicht zufällig auch als Prozentzahl in einer Ausgabe vorkommen (siehe VERBOTEN)
  steuern "kauf?ticker=SXRVd_EQ&stueck=6.08"; steuern "kauf?ticker=TUI1d_EQ&stueck=6.13"
  als tradebot-echt env -C $ZIEL $BASIS/pakete/aktuell/bin/python -c "
from app.journal import Journal
Journal('data/journal.db').log_entry(ticker='SXRVd_EQ', yf_symbol='SXRV.DE', quantity=2.37, entry_price=1200.0, entry_reason='ETF-Ziel 10%', stop_loss=0.0, take_profit=0.0, t212_entry_order_id='77')"
  zeigt "Eingetragen" bot meine_stuecke $MEINE
}
nur_mensch() {                                      # Der Bot hat verkauft, mit genau einer Order. Die Stücke des Menschen liegen noch da, und auch sie sind nicht
                                                    # bestellt: Eine Order braucht einen Moment, so lange sieht das Depot noch richtig aus
  muss test "$(orders orders) $(orders offen) $(im_depot)" = "1 0 SXRVd_EQ 3.71 TUI1d_EQ 6.13"
}
haengt() {                                          # ab jetzt „hängt“ der Bot: Der Port ist offen, aber es kommt keine Antwort, und Beenden überhört er
  sudo tee $ZIEL/run.py >/dev/null <<'EOF'
import signal, socket, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 8011))
s.listen()
time.sleep(100000)
EOF
  sudo systemctl enable --quiet --now tradebot-echt
  warten_bis 20 lauscht
}
fertig_ist() {                                      # wartet, bis der Befehl $1 von echtbot.sh zu Ende ist
  local ende=$((SECONDS + 200))
  while pgrep -f "echtbot.sh $1" >/dev/null; do (( SECONDS < ende )) || { echo "HÄNGT: $1"; return 1; }; sleep 0.5; done
}
abgerissen() {                                      # ruft echtbot.sh über eine echte SSH-Verbindung mit Terminal auf und kappt sie, sobald $1 stimmt
  local wann=$1 leitung; shift
  ssh -tt -i $W/haupt "${SSH_WIE[@]}" "$USER@127.0.0.1" "sudo env ${KURZ[*]} bash $ECHTBOT $*" </dev/null >$W/leitung.txt 2>&1 & leitung=$!
  warten_bis 60 eval "$wann"
  kill -9 $leitung; sleep 1
  pgrep -f "echtbot.sh $1" >/dev/null || { echo "MIT DER VERBINDUNG GESTORBEN, oder zu früh fertig: $1"; return 1; }
  fertig_ist "$1"
}

# ---------------------------------------------------------------- Die Fälle
p_rechte() {            # Wem gehört was? Der Bot darf nur nach data/ schreiben, und sonst darf niemand hineinsehen
  grund
  muss test "$(sudo stat -c '%a %U %G' $ETC/schluessel.env $ETC/dashboard.env | sort -u)" = "600 root root"
  muss test "$(sudo stat -c '%a %U %G' $BASIS $ETC | sort -u)" = "2750 root tradebot-echt"
  muss test "$(sudo stat -c '%a %U %G' $ZIEL)" = "2750 root tradebot-echt"
  muss test "$(sudo stat -c '%a %U %G' $ZIEL/data)" = "2700 tradebot-echt tradebot-echt"
  sudo find $BASIS $ETC -path $ZIEL/data -prune -o ! -type l \( ! -user root -o -perm /027 \) -printf '%M %u %g %p\n' > $W/rechte.txt
  muss test -z "$(head -5 $W/rechte.txt)"
  muss test "$(readlink /usr/local/sbin/echtbot)" = $ZIEL/server/echtbot.sh
  darf_nicht "Dienst: inactive" bash "$ECHTBOT" status       # als normaler Benutzer aufgerufen, holt es sich die Rechte selbst. Rückgabewert 1 = er steht
  darf_nicht "Dienst: inactive" sudo echtbot status          # der kurze Name
}

p_einstellung_weg() {   # Verschwindet settings.local.json im Betrieb, darf er nicht in den Swing-Modus aus settings.json fallen, und jemand muss es merken
  mit_ntfy "2027-01-05 10:00"; starten
  sudo mv $ZIEL/settings.local.json $W/weg.json
  sleep 25
  sudo journalctl -u tradebot-echt -n 60 -o cat --no-pager > $W/weg.log
  muss grep -q "strategy_mode ist 'swing', erlaubt ist nur 'etf'" $W/weg.log
  muss test "$(orders orders)" = 0
  darf_nicht "Letzter Fehler: settings.json oder settings.local.json ist fehlerhaft" bot status      # er lebt und nennt den Grund, statt mit „Fehler 500“ zu antworten
  nachsehen; muss status_sagt "Er meldet aber seit Di 05.01. um 10:0"                                # auch für den Wächter ist er nicht tot
  darf_nicht "ALARM: Die Einstellungen fehlen" bot status
  darf_nicht "ALARM: Die Einstellungen fehlen" env SSH_ORIGINAL_COMMAND=status-echt bash "$HIER/server/nur_lesen.sh"
  darf_nicht "ALARM: Die Einstellungen fehlen" bot scharf 10 $JA $MAC
  zeigt "Entschärft" bot entschaerfen               # legt sie neu an
  muss test "$(stufe)" = false
  zeigt "1. Er sieht nur zu und handelt nicht" bot status
}

p_mac_wieder_an() {     # Angehalten, und inzwischen läuft vielleicht wieder der Mac. Er wartet nur und gibt keine Order: Dann hilft nur fragen
  laufen; scharf_gehen
  zeigt "SCHARF" bot scharf 9 $JA                   # solange er durchläuft, genügt eine Antwort
  zeigt "ist aus und bleibt es" bot stoppen
  starten
  darf_nicht "Ist der Bot auf dem Mac aus" bot scharf 10 $JA
  muss test "$(stufe)" = false
}

p_zaehlung() {          # Die Tage beim Übungs-Bot: Es zählen Tage, nicht Zeilen, nur mit einer Antwort von Trading 212, und nur genau dieser Handelscode
  grund
  zeigt "Mit diesem Handelscode lief er bisher an 7 Tagen" bot pruefen
  darf_nicht "lief der Übungs-Bot erst an 6 Tagen" bot aktualisieren "$SECHS"      # die lag 8 Tage da, aber an zweien kam nur ein Fehler
}
p_schluessel_falsch() { # Zugangsdaten, die nicht passen: Nichts wird eingetragen
  grund
  local vorher; vorher=$(sudo sha256sum $ETC/schluessel.env)
  abgelehnt() { darf_nicht "$1" bot schluessel; muss test "$(sudo sha256sum $ETC/schluessel.env)" = "$vorher"; }
  abgelehnt "T212_ENVIRONMENT ist nicht live"        <<<"${ZUGANG/live/practice}"
  abgelehnt "ENABLE_LIVE_TRADING ist nicht true"     <<<"${ZUGANG/true/false}"
  abgelehnt "T212_ENVIRONMENT steht mehrfach darin"  <<<"$ZUGANG"$'\n'"T212_ENVIRONMENT=live"
  abgelehnt "T212_API_KEY steht mehrfach darin"      <<<"$ZUGANG"$'\n'"T212_API_KEY=noch-einer"
  abgelehnt "T212_API_SECRET fehlt"                  <<<"$(grep -v SECRET <<<"$ZUGANG")"
  abgelehnt "Zeile 5 gehört nicht hierher"           <<<"$ZUGANG"$'\n'"DASHBOARD_HOST=0.0.0.0"
  abgelehnt "PUSH_URL fängt nicht mit https:// an"   <<<"$ZUGANG"$'\n'"PUSH_URL=http://push.invalid/x"
  abgelehnt "T212_ENVIRONMENT fehlt"                 <<<""
  abgelehnt "nimmt den Schlüssel nicht an"           <<<"${ZUGANG/echt-geheim/falsch}"
  steuern "stoerung?pfad=/equity/history/orders&code=403"
  abgelehnt "fehlt ein Recht"                        <<<"$ZUGANG"
  steuern "stoerung?pfad=/equity/history/orders"
  steuern "stoerung?code=503"
  abgelehnt "Damit kommt der Bot nicht an das echte Konto" <<<"$ZUGANG"
  darf_nicht "kommen aus der Eingabe" ssh -tt -i $W/haupt "${SSH_WIE[@]}" "$USER@127.0.0.1" "sudo bash $ECHTBOT schluessel" </dev/null
}

p_schluessel_doppelt() { # Derselbe Schlüssel bei zwei Bots, auch wenn er dort nur als Notiz steht. Name oder Geheimnis allein reicht
  grund
  local notiz
  for notiz in echt-name echt-geheim; do
    echo "# alt: $notiz" | als tradebot tee $ALT/.env >/dev/null
    darf_nicht "steht auch in $ALT/.env" bot schluessel <<<"$ZUGANG"
  done
  als tradebot rm $ALT/.env
  darf_nicht "steht auch in $UEBUNG/.env" bot schluessel <<<"${ZUGANG/echt-name/uebung-name}"
}

p_schluessel_gut() {    # Zugangsdaten eintragen, auch mit Windows-Zeilenenden. PUSH_URL fehlt: Es warnt
  grund
  sudo rm $ETC/schluessel.env
  zeigt "WARNUNG: PUSH_URL fehlt" bot schluessel <<<"$(sed 's/=\(.*\)$/="\1"\r/' <<<"$ZUGANG")"
  muss test "$(sudo cat $ETC/schluessel.env)" = "$ZUGANG"
  muss test "$(sudo stat -c '%a %U %G' $ETC/schluessel.env)" = "600 root root"
  local aus; aus=$(zeigt "Eingetragen" bot schluessel <<<"$ZUGANG"$'\n'"PUSH_URL=https://push.invalid/thema")
  if grep -q WARNUNG <<<"$aus"; then echo "FALSCHE WARNUNG"; false; fi
  muss test "$(sudo ls $ETC | tr '\n' ' ')" = "dashboard.env grenze schluessel.env "      # keine Kopie mit dem alten Schlüssel
  starten
  darf_nicht "Der Bot läuft. Erst: stoppen" bot schluessel <<<"$ZUGANG"
}

p_start() {             # Stufe 1: Er läuft, sieht das Konto und handelt nicht
  grund
  local text aus vorher; aus=$(zeigt "Läuft in Stufe 1" bot starten); echo "$aus"
  for text in "Umgebung: LIVE (echtes Geld!)" "Bot: RUNNING" "Stufe: 1. Er sieht nur zu und handelt nicht" "Ziel laut Taktik" "Im Depot: nichts" "Kaufsperre: keine" \
              "WARNUNG: PUSH_URL fehlt" "Ist der Bot auf dem Mac aus"; do muss grep -qF "$text" <<<"$aus"; done
  muss test "$(zustand)" = "active enabled"
  muss test "$(ps -o user:20= -p "$(prozess)" | tr -d " ")" = tradebot-echt
  muss test "$(ss -Hltn 'sport = :8011' | awk '{print $4}')" = 127.0.0.1:8011
  darf_nicht "Der Dienst läuft schon" bot starten
  vorher=$(anfragen live); sleep 25; muss test "$(anfragen live)" -gt "$vorher"
  muss test "$(orders orders)" = 0
  zeigt "kein Handel mit echtem Geld" bot status             # diese Meldung kommt auch aufs Handy
}

p_start_gestoert() {    # Trading 212 lehnt den Schlüssel ab: Der Dienst geht wieder aus
  grund
  steuern "stoerung?code=401"
  darf_nicht "Der Bot läuft nicht sauber" bot starten
  muss test "$(zustand)" = "inactive disabled"
}

p_start_entwaffnet() {  # Wie auch immer der Dienst ausging: „starten“ fängt in Stufe 1 an
  laufen; scharf_gehen
  sudo systemctl disable --quiet --now tradebot-echt         # an echtbot.sh vorbei
  muss test "$(stufe)" = true
  zeigt "Läuft in Stufe 1" bot starten
  muss test "$(stufe)" = false
}

p_port() {              # Auf dem Port lauscht ein fremdes Programm: Der Bot startet nicht, und niemand schickt ihm das Passwort
  grund
  cat > $W/fremd.py <<'EOF'
import http.server, sys
class Fremd(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        open(sys.argv[1], "a").write(f"{self.path} {self.headers.get('Authorization')}\n")
        self.send_response(200); self.end_headers()
http.server.HTTPServer(("127.0.0.1", 8011), Fremd).serve_forever()
EOF
  rm -f $W/fremd.txt; python3 $W/fremd.py $W/fremd.txt 2>/dev/null & local fremd=$!
  warten_bis 10 lauscht
  darf_nicht "Port 8011 ist belegt" bot starten
  muss test "$(zustand)" = "inactive disabled"
  darf_nicht "Bot antwortet nicht" bot status
  muss test ! -e $W/fremd.txt
  kill $fremd
}

p_zweiter_zugang() {    # Der alte Bot auf dem Server hätte auch einen Zugang zum echten Konto
  grund
  echo ' T212_ENVIRONMENT = "Live"' | als tradebot tee $ALT/.env >/dev/null
  darf_nicht "steht auch ein Zugang zum echten Konto" bot starten
  muss test "$(zustand)" = "inactive disabled"
}

p_kontrolle() {         # Jemand ändert etwas von Hand, an echtbot.sh vorbei: Der Dienst startet nicht
  grund
  verdorben() {         # $1 = erwarteter Grund, danach der Befehl, der etwas verdirbt
    local seit; "${@:2}"
    seit=$(date +%s)
    if sudo systemctl start tradebot-echt 2>/dev/null; then echo "DER DIENST STARTET TROTZDEM, obwohl: $1"; return 1; fi
    sudo systemctl stop tradebot-echt; sudo journalctl --sync
    sudo journalctl -u tradebot-echt --since "@$seit" -o cat --no-pager -q | grep -F "NICHT GESTARTET" | muss grep -F "$1"
    sudo cp -a $W/gut/settings.local.json $ZIEL/; sudo rm -rf $ETC $ZIEL/.env; sudo cp -a $W/gut/etc $ETC
  }
  local e=$ZIEL/settings.local.json z=$ETC/schluessel.env
  verdorben "strategy_mode ist 'swing'"           sudo sed -i 's/"strategy_mode": "etf"/"strategy_mode": "swing"/' $e
  verdorben "etf_taktik ist 'halten_nasdaq'"      sudo sed -i 's/h1_bremse/halten_nasdaq/' $e
  verdorben "der Einsatz ist 50 %"                sudo sed -i 's/"etf_einsatz_pct": 10/"etf_einsatz_pct": 50/' $e
  verdorben "der Not-Aus steht auf 0 %"           sudo sed -i 's/"equity_kill_pct": 10/"equity_kill_pct": 0/' $e
  verdorben "etf_echtgeld ist weder"              sudo sed -i 's/"etf_echtgeld": false/"etf_echtgeld": "ja"/' $e
  verdorben "das ist nicht das echte Konto"       sudo sed -i 's/live/practice/' $z
  verdorben "das ist nicht das echte Konto"       sudo sed -i 's/true/false/' $z
  verdorben "das Dashboard wäre von außen"        sudo sed -i '$ a DASHBOARD_HOST=0.0.0.0' $z
  verdorben "das Dashboard hat kein Passwort"     sudo sed -i 's/^DASHBOARD_PASSWORD=.*/DASHBOARD_PASSWORD=/' $ETC/dashboard.env
  verdorben "die Grenze für den Einsatz"          sudo sed -i 's/10/100/' $ETC/grenze
  verdorben "könnte jemand anderes als root"      sudo chown tradebot-echt $ETC/grenze
  verdorben "könnte jemand anderes als root"      sudo chmod 660 $e
  swing() { als tradebot-echt env -C $ZIEL $BASIS/pakete/aktuell/bin/python -c "
from app.journal import Journal
Journal('data/journal.db').log_entry(ticker='AAPL_US_EQ', yf_symbol='AAPL', quantity=1, entry_price=200.0, entry_reason='vom Mac', stop_loss=190.0, take_profit=230.0, t212_entry_order_id='78')"; }
  verdorben "offene Trades in AAPL_US_EQ"         swing; sudo rm $ZIEL/data/journal.db
  verdorben "liegt eine .env"                     sudo touch $ZIEL/.env
  local teil
  for teil in $ZIEL/app/etf_modus.py $ZIEL/server $BASIS $BASIS/pakete $ETC; do      # Der Bot könnte sein Programm ändern
    verdorben "$teil könnte jemand anderes als root" sudo chmod g+w $teil; sudo chmod g-w $teil
  done
  sudo systemctl start tradebot-echt                         # und ohne Änderung startet er
}

p_geheim() {            # Niemand kommt an den Schlüssel, auch nicht der Benutzer „tradebot“, und er erscheint nirgends
  grund
  (while :; do ps -eo args; done > $W/ps.txt) & local spion=$!          # schreibt die Prozessliste mit, während die Befehle laufen
  bot schluessel <<<"$ZUGANG"; bot starten; bot meine_stuecke; bot scharf 10 $JA $MAC; bot status
  kill $spion; wait $spion 2>/dev/null || true
  local pid was; pid=$(prozess)
  sudo cat /proc/$pid/environ | tr '\0' '\n' > $W/umgebung.txt
  muss grep -q echt-geheim $W/umgebung.txt                              # der Bot hat ihn. Sonst sagten die nächsten Zeilen nichts
  for was in $ETC/schluessel.env $ETC/dashboard.env /proc/$pid/environ $ZIEL/settings.local.json $ZIEL/data/bot.log $ZIEL/data/journal.db; do
    muss sudo test -r $was
    darf_nicht "Permission denied" als tradebot cat $was
  done
  darf_nicht "Permission denied" als tradebot ls $BASIS
  darf_nicht "Permission denied" als tradebot tee -a $ZIEL/run.py </dev/null
  darf_nicht "not permitted" als tradebot /usr/bin/kill $pid
  muss test "$(als tradebot curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8011/api/status)" = 401
  muss test "$(als tradebot curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8011/api/kill)" = 401
  muss grep -q "echt_konto.py bereit" $W/ps.txt                         # die Liste ist nicht leer
  { als tradebot systemctl show tradebot-echt; als tradebot systemctl cat tradebot-echt; als tradebot ps auxeww; } > $W/blick.txt 2>&1
  sudo journalctl --no-pager -o cat > $W/journal.txt
  sudo sh -c "cat $ZIEL/data/*" > $W/daten.txt
  for was in ps.txt blick.txt journal.txt daten.txt; do
    if grep -aqE "echt-geheim|echt-name|$PASSWORT" $W/$was; then echo "SCHLÜSSEL ODER PASSWORT IN $was"; false; fi
  done
  printf '%s\n' echt-geheim "$PASSWORT" > $W/muster                     # als Datei, denn was hinter sudo steht, landet im Protokoll
  sudo grep -rlF -D skip -f $W/muster --exclude-dir=probe-echt --exclude-dir=server /etc /opt/tradebot /opt/tradebot-echt /opt/probe /tmp /run /var/log /var/cache/tradebot-echt \
    /var/lib/systemd /root /home/runner/work 2>/dev/null | sort > $W/fundorte.txt || true
  muss diff <(printf '%s\n' $ETC/dashboard.env $ETC/schluessel.env) $W/fundorte.txt
}

p_speicherabbild() {    # Er stürzt hart ab, und Ubuntu hebt ein Abbild seines Speichers auf: Der Schlüssel steht nicht darin
  laufen
  local ort=/var/lib/systemd/coredump                        # hier bei GitHub. Auf dem Server liegt es vielleicht in /var/crash, aus derselben Quelle
  sudo sh -c "rm -f $ort/*"
  sudo kill -SEGV "$(prozess)"
  warten_bis 60 sudo sh -c "ls $ort/*.zst"
  sudo sh -c "zstd -dc $ort/*.zst" > $W/abbild
  muss grep -aq python $W/abbild                             # es ist wirklich eines. Sonst sagte die nächste Zeile nichts
  if grep -aqE "echt-geheim|echt-name|$PASSWORT" $W/abbild; then echo "SCHLÜSSEL ODER PASSWORT IM SPEICHERABBILD"; false; fi
}

p_selbst_scharf() {     # Auch mit dem Passwort des Dashboards lässt sich der Bot nicht scharf schalten, und er selbst kann es auch nicht
  laufen
  local vorher; vorher=$(sudo sha256sum $ZIEL/settings.local.json $ZIEL/settings.json)
  curl -s -u "echtbot:$PASSWORT" -X POST -H 'Content-Type: application/json' -d '{"strategy_mode": "swing", "etf_echtgeld": true}' http://127.0.0.1:8011/api/settings | cut -c1-300; echo
  sleep 12
  muss test "$(sudo sha256sum $ZIEL/settings.local.json $ZIEL/settings.json)" = "$vorher"
  darf_nicht "Permission denied" als tradebot-echt tee -a $ZIEL/settings.local.json </dev/null
  darf_nicht "Permission denied" als tradebot-echt touch $ZIEL/neu
  darf_nicht "Permission denied" als tradebot-echt touch $ETC/neu
  zeigt "Stufe: 1" bot status
}

p_scharf_worte() {      # „scharf“ mit falschen Angaben: Nichts ändert sich
  laufen
  local pid worte; pid=$(prozess)
  for worte in "" "$JA" "0 $JA" "100 $JA" "7.5 $JA" "-5 $JA" "zehn $JA" "10% $JA"; do darf_nicht "Aufruf: scharf EINSATZ" bot scharf $worte; done
  darf_nicht "Vereinbart sind höchstens 10 %" bot scharf 11 $JA $MAC
  darf_nicht "Hat Dilara zugestimmt" bot scharf 10
  darf_nicht "Hat Dilara zugestimmt" bot scharf 10 ja
  darf_nicht "Nie zwei Bots auf einem Konto" bot scharf 10 $JA
  darf_nicht "Nie zwei Bots auf einem Konto" bot scharf 10 $JA ja
  muss test "$(stufe) $(prozess)" = "false $pid"
}

p_scharf() {            # Scharf schalten, überlebt Absturz und Neustart, Einsatz ändern, entschärfen, stoppen
  laufen
  scharf_gehen
  zeigt "Stufe: 2, SCHARF. Er handelt mit echtem Geld | Einsatz höchstens 10 %" bot status
  local alt; alt=$(prozess); sudo kill -9 "$alt"             # Absturz: Er kommt von selbst wieder, und zwar scharf
  warten_bis 90 bot status; muss test "$(prozess)" != "$alt"; zeigt "Neustarts: 1" bot status
  sudo systemctl stop tradebot-echt; sudo systemctl start tradebot-echt      # wie ein Neustart des Servers
  warten_bis 90 bot status; muss status_sagt "Stufe: 2, SCHARF"
  zeigt "höchstens 5 %" bot scharf 5 $JA                     # die Frage nach dem Mac ist schon beantwortet
  darf_nicht "Hat Dilara zugestimmt" bot scharf 10
  zeigt "Entschärft" bot entschaerfen
  muss test "$(zustand) $(stufe)" = "active enabled false"
  zeigt "Stufe: 1" bot status
  scharf_gehen
  zeigt "Der echte Bot ist aus" bot stoppen
  muss test "$(zustand) $(stufe)" = "inactive disabled false"
  darf_nicht "Der Bot läuft nicht. Erst: starten" bot scharf 10 $JA $MAC
  muss test "$(orders orders)" = 0                           # nichts davon hat eine Order ausgelöst
}

p_handel() {            # Die Börse ist offen, und die Taktik will kaufen: In Stufe 1 geht keine Order raus, nach „scharf“ höchstens für den Einsatz
  laufen; boerse auf; sleep 25
  muss test "$(orders orders)" = 0
  scharf_gehen
  warten_bis 60 eval 'test -n "$(im_depot)"'
  muss test "$(im_depot)" = "SXRVd_EQ 0.4166"                # 10 % von 5000 sind 500, ein Stück kostet 1200
  warten_bis 60 status_sagt "SXRVd_EQ (gehört dem Bot)"
  sudo kill -9 "$(prozess)"; warten_bis 90 bot status; sleep 15      # Absturz gleich nach dem Kauf: Er kauft nicht noch einmal
  muss test "$(im_depot)" = "SXRVd_EQ 0.4166"
  zeigt "höchstens 5 %" bot scharf 5 $JA                     # die eigene Order hält er nicht für die eines anderen Bots
  warten_bis 60 eval 'test "$(im_depot)" != "SXRVd_EQ 0.4166"'      # der neue Einsatz gilt gleich, nicht erst ab morgen
  muss test "$(im_depot)" = "SXRVd_EQ 0.2125"                # nicht genau die Hälfte: Der Nachbau rechnet in Dollar ab
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen
  muss test -z "$(im_depot)"
  starten; sleep 25
  muss test -z "$(im_depot)"                                 # und in Stufe 1 kauft er es nicht zurück
}

p_scharf_gescheitert() { # Nach dem Umschalten läuft er nicht sauber: zurück auf Stufe 1
  laufen
  sudo sed -i 's/^import uvicorn/import json, uvicorn; assert not json.load(open("settings.local.json"))["etf_echtgeld"]/' $ZIEL/run.py      # stürzt nur ab, wenn er scharf ist
  darf_nicht "Der Bot läuft wieder. Es gilt: Stufe 1, er handelt nicht" bot scharf 10 $JA $MAC
  muss test "$(zustand) $(stufe)" = "active enabled false"
  bot status
}

p_scharf_gekauft() {    # Gleich nach dem Umschalten kauft er, und im selben Moment stirbt er und kommt nicht wieder hoch. „scharf“ gibt auf, aber der Kauf läuft: Das muss es sagen
  laufen; boerse auf
  { until [ "$(orders offen)$(im_depot)" != 0 ]; do sleep 0.05; done; sudo chown tradebot-echt $ETC/grenze; sudo systemctl kill --signal=KILL tradebot-echt; } >/dev/null 2>&1 &
  darf_nicht "Dem Bot gehört noch etwas in SXRVd_EQ" bot scharf 10 $JA $MAC
  muss test "$(stufe)" = false
}

p_kauf_unterwegs() {    # Er kauft, und danach zeigt Trading 212 das Depot nicht mehr. Im Journal steht also noch nichts. Wer ihn jetzt anhält, muss trotzdem von dem Kauf hören
  laufen; boerse auf
  { until [ "$(orders offen)$(im_depot)" != 0 ]; do sleep 0.05; done; steuern "stoerung?pfad=/equity/portfolio&code=503"; } >/dev/null 2>&1 &
  scharf_gehen
  zeigt "SXRVd_EQ (ein Kauf ist noch unterwegs)" bot entschaerfen
  zeigt "SXRVd_EQ (ein Kauf ist noch unterwegs)" bot stoppen
}

p_stuecke_fremd() {     # Im Depot liegt etwas, mit dem der Bot nie handelt: erst klären, dann scharf
  grund
  steuern "kauf?ticker=TUI1d_EQ&stueck=6.13"
  starten
  zeigt "TUI1d_EQ (UNGEKLÄRT)" bot status
  darf_nicht "ungeklärt, wem die Stücke gehören: TUI1d_EQ" bot scharf 10 $JA $MAC
  zeigt "Gehört das UNGEKLÄRTE dir" bot meine_stuecke
  darf_nicht "Aufruf: meine_stuecke" bot meine_stuecke ja
  muss sudo test ! -e $ZIEL/data/eigene_bestaende.json
  zeigt "TUI1d_EQ: gehört einem Menschen" bot meine_stuecke $MEINE
  muss test "$(sudo stat -c %U $ZIEL/data/eigene_bestaende.json)" = tradebot-echt
  scharf_gehen
}

p_stuecke_etf() {       # Ein Mensch hat Stücke desselben ETF: Der Bot sperrt sich, bis sie eingetragen sind
  laufen
  steuern "kauf?ticker=SXRVd_EQ&stueck=3.71"
  warten_bis 90 status_sagt "Letzter Fehler: Keine neuen Käufe"
  darf_nicht "Kaufsperre: Bei Trading 212" bot status
  darf_nicht "meldet einen Fehler" bot scharf 10 $JA $MAC
  zeigt "SXRVd_EQ: gehört einem Menschen" bot meine_stuecke $MEINE
  warten_bis 90 bot status                                   # die Sperre löst der Bot selbst
  zeigt "Kaufsperre: keine" bot status
  steuern "kauf?ticker=SXRVd_EQ&stueck=2.37"
  warten_bis 90 status_sagt "Kaufsperre: Bei Trading 212"
  bot stoppen
  darf_nicht "Liegen ungeklärte Stücke im Depot" bot starten
  zeigt "SXRVd_EQ: gehört einem Menschen" bot meine_stuecke $MEINE
  starten; scharf_gehen
  muss test "$(orders orders) $(im_depot)" = "0 SXRVd_EQ 6.08"      # der Bot hat nichts davon angefasst
}

p_zweiter_bot() {       # Ein anderes Programm handelt an diesem Konto: Es gibt kein „scharf“
  laufen
  steuern "order?herkunft=API"
  darf_nicht "Ein ANDERES Programm handelt an diesem Konto" bot scharf 10 $JA $MAC
  muss test "$(stufe)" = false
  bot stoppen; starten                                       # dort ausgeschaltet, hier neu angefangen: Dann zählt nur, was danach kommt
  darf_nicht "Davor schon: SXRVd_EQ vom" bot scharf 10 $JA
  scharf_gehen
  zeigt "Anderes Programm am Konto: keins" bot pruefen
  steuern "order?herkunft=API"                               # und wenn erst jetzt eins dazukommt, muss es auch jemand sagen
  zeigt "Anderes Programm am Konto: JA" bot pruefen
}

p_wer_war_das() {       # Orders ohne Absender, offene Orders und Orders eines Menschen
  laufen
  steuern "order?herkunft="
  darf_nicht "Ein ANDERES Programm handelt an diesem Konto" bot scharf 10 $JA $MAC
  steuern neu
  steuern "order?herkunft=API&alter=9000&status=NEW"
  darf_nicht "eine offene Order da, die ein anderes Programm gegeben hat" bot scharf 10 $JA $MAC
  steuern neu
  steuern "order?herkunft=IOS&status=NEW"
  darf_nicht "Ein Mensch hat eine offene Order in dem ETF" bot scharf 10 $JA $MAC
  steuern neu
  steuern "order?herkunft=IOS&ticker=TUI1d_EQ"; steuern "order?herkunft=ANDROID&ticker=TUI1d_EQ&status=NEW"
  scharf_gehen                                               # was ein Mensch in anderen Titeln macht, stört nicht
}

p_grenze() {            # Die erste Woche 10 %, danach höchstens 50 %, und nur mit Dilaras Ja
  laufen
  local worte
  for worte in "" "51 $JA" "0 $JA" "zehn $JA"; do darf_nicht "Aufruf: grenze ZAHL" bot grenze $worte; done
  darf_nicht "Hat Dilara zugestimmt" bot grenze 20
  darf_nicht "Sie beginnt mit dem ersten" bot grenze 11 $JA
  scharf_gehen
  darf_nicht "Sie begann am" bot grenze 11 $JA
  sudo sh -c "echo $(($(date +%s) - 7 * 86400 + 60)) > $ETC/erstmals-scharf"
  darf_nicht "Sie begann am" bot grenze 11 $JA
  sudo sh -c "echo $(($(date +%s) - 7 * 86400 - 60)) > $ETC/erstmals-scharf"
  zeigt "Die Grenze ist jetzt 50 %" bot grenze 50 $JA
  zeigt "Einsatz höchstens 10 %, vereinbarte Grenze 50 %" bot status      # der Einsatz bleibt, bis jemand „scharf“ sagt
  zeigt "höchstens 50 % des Kontos" bot scharf 50 $JA
  darf_nicht "Der Bot handelt gerade mit 50 %" bot grenze 10 $JA
  zeigt "Entschärft" bot entschaerfen
  zeigt "Die Grenze ist jetzt 10 %" bot grenze 10 $JA
  darf_nicht "Vereinbart sind höchstens 10 %" bot scharf 50 $JA
}

p_verkauf() {           # NOTFALL: Die Stücke des Bots sind verkauft, die eines Menschen liegen noch da, und der Bot ist aus
  grund; bestand; starten
  zeigt "SXRVd_EQ (gehört dem Bot und gehört einem Menschen)" bot status
  scharf_gehen
  zeigt "Dem Bot gehört noch etwas in SXRVd_EQ" bot entschaerfen
  scharf_gehen
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen
  nur_mensch
  muss test "$(zustand) $(stufe)" = "inactive disabled false"
  zeigt "Bot: RUNNING" bot starten                           # der Kill-Switch hat „Stop“ gedrückt und gemerkt. „starten“ drückt „Start“
}

p_journal_weg() {       # NOTFALL: Das Journal fehlt. Verkaufen kann er dann nichts, aber er muss sagen, dass noch etwas daliegt
  local lauf
  for lauf in aus an; do
    grund; bestand
    sudo rm $ZIEL/data/journal.db
    if [ $lauf = an ]; then sudo systemctl enable --quiet --now tradebot-echt; warten_bis 60 eval '[[ $(bot status 2>&1 || true) == *"Bot: RUNNING"* ]]'; fi
    darf_nicht "NOCH OFFEN: Im Depot liegen Stücke von SXRVd_EQ" bot alles_verkaufen
    muss test "$(zustand) $(stufe)" = "inactive disabled false"
  done
}

p_kaputte_werte() {     # NOTFALL: Die Grenze steht leer da (die Platte war voll), oder settings.json ist nur halb geschrieben. Verkauft wird trotzdem
  grund; bestand
  sudo truncate -s 0 $ETC/grenze
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen
  nur_mensch
  muss sudo python3 -c "import json; json.load(open('$ZIEL/settings.local.json'))"
  grund; bestand
  sudo truncate -s 300 $ZIEL/settings.json
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen
  nur_mensch
}

p_platte_voll() {       # NOTFALL, und auf der Platte ist kein Byte mehr frei: Verkauft wird trotzdem, genau einmal. Auf dem Bildschirm steht nur das Ergebnis
  grund; bestand
  sudo rm -rf $W/daten; sudo cp -a $ZIEL/data $W/daten
  sudo mount -t tmpfs -o size=4M klein $ZIEL/data            # data/ bekommt eine eigene kleine Platte, und die wird voll
  trap 'sudo umount -l $ZIEL/data; kill $(jobs -p) 2>/dev/null || true' EXIT
  sudo cp -a $W/daten/. $ZIEL/data/; sudo chown --reference=$W/daten $ZIEL/data; sudo chmod --reference=$W/daten $ZIEL/data
  sudo sh -c "cat /dev/zero > $ZIEL/data/voll" 2>/dev/null || true
  darf_nicht "No space left" sudo sh -c "head -c 9000 /dev/zero > $ZIEL/data/noch_eine"
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen | tee $W/aus.txt
  muss test "$(wc -l < $W/aus.txt)" -lt 15
  nur_mensch
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen      # noch einmal gedrückt: Im Journal steht der Verkauf noch nicht, bei Trading 212 schon
  nur_mensch
}

p_haengt() {            # NOTFALL: Der Bot hängt. Verkaufen und anhalten gehen trotzdem
  grund; bestand; haengt
  local anfang=$SECONDS
  darf_nicht "Bot antwortet nicht" bot status
  zeigt "Ein eigener Prozess verkauft an seiner Stelle" bot alles_verkaufen
  echo "gedauert: $((SECONDS - anfang)) s"
  muss test $((SECONDS - anfang)) -lt 240
  nur_mensch
  muss test "$(zustand) $(stufe)" = "inactive disabled false"
  haengt
  zeigt "Der echte Bot ist aus" bot stoppen
  muss test "$(zustand)" = "inactive disabled"
}

p_noch_einmal() {       # NOTFALL: Der erste Verkauf läuft noch, da ruft ihn jemand noch einmal auf, zum Beispiel nach einer abgerissenen Verbindung
  grund; bestand; haengt
  local erstes
  { trap - ERR; bot alles_verkaufen; } >$W/fenster.txt 2>&1 & erstes=$!
  warten_bis 20 eval 'test "$(zustand)" = "active disabled"'             # jetzt fragt er zehn Sekunden lang den hängenden Bot
  zeigt "Ein Notverkauf läuft schon" bot alles_verkaufen     # wartet auf den ersten und findet danach nichts mehr
  wait $erstes || { cat $W/fenster.txt; false; }
  nur_mensch
  muss test "$(zustand)" = "inactive disabled"
}

p_helfer_stirbt() {     # NOTFALL: Die Einstellungen sind weg, und das Programm, das den hängenden Bot fragt, stirbt. Verkauft wird trotzdem
  grund; bestand; haengt
  sudo rm $ZIEL/settings.local.json
  local verkauf
  { trap - ERR; bot alles_verkaufen; } >$W/fenster.txt 2>&1 & verkauf=$!
  warten_bis 20 pgrep -f 'echt_status[.]py kill'
  sudo pkill -KILL -f 'echt_status[.]py kill'                # die Klammern, damit es sich nicht selbst trifft
  wait $verkauf || { cat $W/fenster.txt; false; }
  nur_mensch
  muss test "$(zustand) $(stufe)" = "inactive disabled false"
}

p_boerse_zu() {         # NOTFALL bei geschlossener Börse: Es bleibt genau eine Verkaufsorder liegen, egal wie oft man drückt. Am Morgen danach ist verkauft
  grund; bestand
  steuern boerse_zu
  darf_nicht "Liegt dort ein Verkauf" bot alles_verkaufen    # hier ist der Dienst aus
  darf_nicht "Liegt dort ein Verkauf" bot alles_verkaufen
  muss test "$(orders orders) $(orders offen)" = "1 1"
  bot starten || true
  darf_nicht "Liegt dort ein Verkauf" bot alles_verkaufen    # und hier läuft er vielleicht
  muss test "$(orders orders) $(orders offen)" = "1 1"
  steuern boerse_auf                                         # am Morgen führt Trading 212 sie aus
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen      # und wer dann zur Sicherheit noch einmal drückt, verkauft nichts ein zweites Mal
  nur_mensch
}

p_morgen_danach() {     # Dasselbe, aber am Morgen startet jemand gleich wieder den Bot: Er trägt den Verkauf selbst nach, und es kann weitergehen
  grund; bestand
  steuern boerse_zu
  darf_nicht "Liegt dort ein Verkauf" bot alles_verkaufen
  steuern boerse_auf
  starten
  warten_bis 60 status_sagt "Im Depot: SXRVd_EQ (gehört einem Menschen); TUI1d_EQ (gehört einem Menschen)"
  scharf_gehen
  nur_mensch
}

p_schluessel_weg() {    # NOTFALL, aber der Schlüssel ist in der App gelöscht: Das Skript sagt, dass jetzt nur noch die App hilft
  grund; bestand
  steuern "stoerung?code=401"
  darf_nicht "hilft nur noch die App" bot alles_verkaufen
  darf_nicht "Trading 212 antwortet gerade nicht" bot meine_stuecke
  steuern "stoerung"
  starten
  steuern "stoerung?code=401"
  darf_nicht "hilft nur noch die App" bot alles_verkaufen    # dasselbe, während der Bot läuft
  muss test "$(zustand) $(stufe)" = "inactive disabled false"
  steuern "stoerung"
  sudo rm $ETC/schluessel.env                                # und hier fehlt er auf dem Server
  darf_nicht "Der Notverkauf ging nicht" bot alles_verkaufen
}

p_klemmt() {            # Etwas lässt sich nicht ändern, wie bei voller Platte: Der Bot geht trotzdem aus, und das Skript sagt, was nicht ging
  laufen; scharf_gehen
  sudo chattr +i $ZIEL/settings.local.json
  darf_nicht "Deshalb ist der Bot jetzt ganz aus" bot entschaerfen
  muss test "$(zustand)" = "inactive disabled"
  zeigt "Beim nächsten Start wäre er noch scharf" bot stoppen
  laufen; scharf_gehen
  sudo chown tradebot-echt $ETC/grenze                       # die Kontrolle vor dem Start lehnt jetzt ab
  darf_nicht "Entschärft, aber der Dienst ließ sich nicht neu starten" bot entschaerfen
  laufen
  sudo chattr +i $DIENSTDATEI
  darf_nicht "Auch das Zurückschalten ging nicht" bot aktualisieren "$GUT"
  muss test "$(fassung) $(systemctl is-active tradebot-echt || true)" = "$START inactive"
  muss sudo test -e $ETC/umbau                               # so startet er auch nach einem Neustart des Servers nicht
}

p_fassung() {           # Welche Fassung darf ins echte Konto? Dazu: GitHub weg, Pakete weg
  grund
  darf_nicht "Aufruf: aktualisieren COMMIT" bot aktualisieren
  darf_nicht "gibt es nicht" bot aktualisieren 0123456789012345678901234567890123456789
  darf_nicht "COMMIT ist die Nummer einer Fassung" bot aktualisieren main
  darf_nicht "steht nicht in main" bot aktualisieren "$ZWEIG"
  darf_nicht "ist älter als dieses Skript" bot aktualisieren "$URALT"
  darf_nicht "lief der Übungs-Bot erst an 0 Tagen" bot aktualisieren "$NEU"
  darf_nicht "lief der Übungs-Bot erst an 6 Tagen" bot aktualisieren "$SECHS"
  darf_nicht "keine Python-Umgebung zu dieser requirements.txt" bot aktualisieren "$PAKET"
  local dort; dort=$UEBUNG-pakete/$(git -C $W/repo show "$PAKET:requirements.txt" | sha256sum | cut -c1-12)
  als tradebot mkdir -p "$dort/bin"; printf '#!/bin/sh\necho idna==3.7\n' | als tradebot tee "$dort/bin/python" >/dev/null; als tradebot chmod +x "$dort/bin/python"
  darf_nicht "ließen sich nicht holen" bot aktualisieren "$PAKET"
  als tradebot rm -r "$dort"
  echo "# von Hand" | als tradebot tee -a $UEBUNG/app/main.py >/dev/null
  darf_nicht "Beim Übungs-Bot wurde der Handelscode von Hand geändert" bot aktualisieren "$GUT"
  als tradebot git -C $UEBUNG checkout --quiet -- app/main.py
  sudo mv /opt/probe/github.git /opt/probe/weg
  darf_nicht "GitHub nicht erreichbar" bot aktualisieren "$GUT"
  sudo mv /opt/probe/weg /opt/probe/github.git
  sudo git -C $BASIS/klon config remote.origin.url /opt/tradebot/github.git
  darf_nicht "holt seinen Code nicht von" bot aktualisieren "$GUT"
  sudo git -C $BASIS/klon config remote.origin.url "$(sed -n 's/^GITHUB=//p' "$HIER/server/echtbot.sh")"
  muss test "$(fassung) $(zustand)" = "$START inactive disabled"
  zeigt "Der Bot war aus und bleibt aus" bot aktualisieren "$GUT"
  muss test "$(fassung) $(zustand)" = "$GUT inactive disabled"
  zeigt "Diese Fassung liegt schon da" bot aktualisieren "$GUT"
}

p_update() {            # Neue Fassung bei laufendem, scharfem Bot: danach läuft er mit ihr und ist noch scharf
  laufen; scharf_gehen
  local alt; alt=$(prozess)
  zeigt "Läuft mit ${GUT:0:7}" sudo env "${KURZ[@]}" echtbot aktualisieren "$GUT"      # hier mit dem eingerichteten Skript, das sich dabei selbst ersetzt
  muss test "$(fassung) $(zustand) $(stufe)" = "$GUT active enabled true"
  muss test "$(prozess)" != "$alt"
  muss sudo test ! -e $BASIS/pruefung
}

p_update_rot() {        # Ein Test ist rot, oder jemand hat von Hand etwas geändert: Der laufende Bot merkt nichts davon
  laufen; scharf_gehen
  local alt; alt=$(prozess)
  darf_nicht "ist rot" bot aktualisieren "$ROT"
  echo | sudo tee -a $ZIEL/watchlist.json >/dev/null
  darf_nicht "von Hand geändert" bot aktualisieren "$GUT"
  muss test "$(fassung) $(prozess) $(stufe)" = "$START $alt true"
}

p_update_kaputt() {     # Die neue Fassung startet nicht: zurück zur alten, und die ist wieder scharf
  laufen; scharf_gehen
  darf_nicht "Zurückgenommen. Es läuft wieder ${START:0:7}" bot aktualisieren "$KAPUTT"
  muss test "$(fassung) $(zustand) $(stufe)" = "$START active enabled true"
  muss test "$(sudo readlink $BASIS/pakete/aktuell)" = "$(sudo cat $W/gut/pakete)"                  # und zwar mit ihren eigenen Paketen
  muss sudo test ! -e $ETC/umbau
  bot status
}

p_update_gestoert() {   # Der Bot meldet schon vorher einen Fehler: kein Update, sonst wäre nachher unklar, woran es liegt
  laufen
  steuern "stoerung?code=503"
  warten_bis 200 status_sagt "Letzter Fehler"
  darf_nicht "meldet gerade einen Fehler" bot aktualisieren "$GUT"
  muss test "$(fassung)" = "$START"
}

p_strom_weg() {         # Strom weg mitten im Umschalten: Halb alter, halb neuer Code läuft nicht an, und das nächste „aktualisieren“ räumt auf
  laufen; scharf_gehen
  sudo systemctl stop tradebot-echt
  echo "$START $(sudo readlink $BASIS/pakete/aktuell)" | sudo tee $ETC/umbau >/dev/null      # so liegt es dann da: die Marke,
  sudo sh -c "umask 027; git -C $ZIEL checkout --quiet $GUT -- server/echtbot.sh; git -C $ZIEL reset --quiet; truncate -s 0 $ZIEL/app/etf_modus.py"      # ein Teil der
  sudo touch $BASIS/klon/.git/worktrees/bot/index.lock                                        # Dateien schon neu, eine leer, und das Schloss von git
  darf_nicht "" sudo systemctl start tradebot-echt
  status_sagt "nur halb umgestellt"
  status_sagt "aktualisieren wurde unterbrochen"
  zeigt "Läuft mit ${GUT:0:7}" bot aktualisieren "$GUT"
  muss test "$(fassung) $(zustand) $(stufe)" = "$GUT active enabled true"
  muss test -z "$(sudo git -C $ZIEL status --porcelain)$(sudo ls $ETC | grep umbau || true)"

  grund                                             # Der Code ist schon ganz der neue, nur die Dienst-Datei noch die alte. „liegt schon da“ wäre falsch
  echo "$START $(sudo readlink $BASIS/pakete/aktuell)" | sudo tee $ETC/umbau >/dev/null
  sudo sh -c "umask 027; git -C $ZIEL checkout --quiet --detach $GUT"; echo "# die alte" | sudo tee -a $DIENSTDATEI >/dev/null
  zeigt "Der Bot war aus und bleibt aus" bot aktualisieren "$GUT"
  muss sudo cmp $DIENSTDATEI $ZIEL/server/tradebot-echt.service
  zeigt "Diese Fassung liegt schon da" bot aktualisieren "$GUT"
}

p_abriss() {            # Die Verbindung reißt mitten im Umschalten ab. Der Bot muss trotzdem wieder laufen
  laufen; scharf_gehen
  bot aktualisieren "$GUT" 2>&1 | {
    sed '/test_swing grün/q'                                 # danach liest niemand mehr mit, wie nach einem Abbruch von SSH
    timeout 60 sh -c 'while systemctl is-active --quiet tradebot-echt; do sleep 0.02; done'
    sudo pkill -HUP -f 'echtbot.sh aktualisieren'
  } || true
  fertig_ist aktualisieren
  muss test "$(fassung) $(zustand) $(stufe)" = "$GUT active enabled true"
  bot status
}

p_abriss_ssh() {        # Dasselbe über eine echte SSH-Verbindung mit Terminal, bei fünf Befehlen
  laufen
  local alt; alt=$(prozess)
  abgerissen "test \"\$(prozess)\" != $alt" scharf 10 $JA $MAC
  muss test "$(zustand) $(stufe)" = "active enabled true"
  alt=$(prozess)
  abgerissen "test \"\$(prozess)\" != $alt" aktualisieren "$GUT"
  muss test "$(fassung) $(zustand) $(stufe)" = "$GUT active enabled true"
  bot status
  alt=$(prozess)
  abgerissen "test \"\$(prozess)\" != $alt" entschaerfen
  muss test "$(zustand) $(stufe)" = "active enabled false"
  grund; haengt
  abgerissen 'test "$(systemctl is-active tradebot-echt)" = deactivating' stoppen      # dieser Bot braucht ein paar Sekunden, bis er aus ist
  muss test "$(zustand)" = "inactive disabled"
  local wann
  for wann in 'test "$(zustand)" = "active disabled"' 'test "$(prozess)" = 0'; do      # während er den hängenden Bot fragt, und mitten im Notverkauf
    grund; bestand; haengt
    abgerissen "$wann" alles_verkaufen
    nur_mensch
    muss test "$(zustand)" = "inactive disabled"
  done
}

p_zweites_fenster() {   # Während im ersten Fenster umgeschaltet wird, hält jemand im zweiten den Bot an: Er bleibt aus
  laufen; scharf_gehen
  local alt erstes; alt=$(prozess)
  { trap - ERR; bot aktualisieren "$GUT"; } >$W/fenster.txt 2>&1 & erstes=$!
  warten_bis 60 eval "test \"\$(prozess)\" != $alt"
  darf_nicht "Gerade läuft schon ein anderer Befehl" bot grenze 5 $JA
  zeigt "Der echte Bot ist aus" bot stoppen
  local ergebnis=0; wait $erstes || ergebnis=$?
  tail -5 $W/fenster.txt
  muss test "$(zustand) $(stufe)" = "inactive disabled false"
  muss test $ergebnis = 1
}

p_entschaerfen_gilt() { # Im ersten Fenster wartet ein neues „scharf“, denn Trading 212 antwortet nicht. Im zweiten entschärft jemand: Das gilt, auch wenn das erste aufgibt
  laufen; scharf_gehen
  local erstes
  { trap - ERR; bot scharf 5 $JA; } >$W/fenster.txt 2>&1 & erstes=$!
  warten_bis 60 eval 'test "$(prozess)" = 0'                 # er ist gerade aus und startet gleich neu
  steuern "stoerung?code=503"
  warten_bis 60 eval 'test "$(prozess)" != 0'
  zeigt "Entschärft" bot entschaerfen                        # wartet genauso lange wie das erste, nur etwas später
  sleep 10; steuern "stoerung"                               # das erste hat also aufgegeben und fährt den Bot mit der alten Einstellung hoch
  if wait $erstes; then echo "HÄTTE SCHEITERN MÜSSEN: scharf"; false; fi
  tail -4 $W/fenster.txt; sauber "$(cat $W/fenster.txt)"
  muss test "$(zustand) $(stufe)" = "active enabled false"
  muss grep -qF "In einem anderen Fenster wurde inzwischen entschärft" $W/fenster.txt
  steuern "stoerung"; scharf_gehen                           # dasselbe, wenn der Bot im ersten Fenster sauber hochfährt: Auch dann darf dort nicht „SCHARF“ stehen
  { trap - ERR; bot scharf 5 $JA; } >$W/fenster.txt 2>&1 & erstes=$!
  warten_bis 60 eval 'test "$(prozess)" = 0'
  warten_bis 60 eval 'test "$(prozess)" != 0'
  zeigt "Entschärft" bot entschaerfen
  if wait $erstes; then echo "HÄTTE SCHEITERN MÜSSEN: scharf im ersten Fenster"; false; fi
  muss grep -qF "In einem anderen Fenster wurde inzwischen entschärft" $W/fenster.txt
  muss test "$(zustand) $(stufe)" = "active enabled false"
}

p_schloss() {           # Zwei Befehle zugleich: Der zweite wartet nicht und ändert nichts. Anhalten geht trotzdem
  laufen
  sudo flock /run/tradebot-echt.schloss sleep 61 & local schloss=$!; sleep 1
  darf_nicht "Gerade läuft schon ein anderer Befehl" bot scharf 10 $JA $MAC
  zeigt "Der echte Bot ist aus" bot stoppen
  sudo pkill -f 'sleep 61' || true; wait $schloss || true
  sudo flock /run/tradebot-echt.notverkauf sleep 62 & schloss=$!; sleep 1
  darf_nicht "NOTVERKAUF: läuft gerade noch" bot status
  darf_nicht "Gerade läuft ein Notverkauf" bot starten
  sudo pkill -f 'sleep 62' || true; wait $schloss || true
}

p_lesezugang() {        # Der Lesezugang zeigt Stand und Daten des echten Bots, sonst nichts
  grund; bestand; starten
  bash "$HIER/server/uebungsbot.sh" lesezugang < $W/lesen.pub
  zeigt "Umgebung: LIVE (echtes Geld!)" fern lesen status-echt
  zeigt "Umgebung: PRACTICE" fern lesen status
  fern lesen daten-echt > $W/lesen.tar
  rm -rf $W/gelesen; mkdir $W/gelesen; tar -xf $W/lesen.tar -C $W/gelesen; ls $W/gelesen | tee $W/inhalt.txt
  muss test "$(python3 -c "import sqlite3; print(sqlite3.connect('$W/gelesen/journal.db').execute('select count(*) from trades').fetchone()[0])")" = 1
  if grep -raqE "$GEHEIM" $W/gelesen; then echo "SCHLÜSSEL IM PAKET"; false; fi
  if grep -E "env|[.]log" $W/inhalt.txt; then echo "ZU VIEL IM PAKET"; false; fi
  local pid versuch; pid=$(prozess)
  for versuch in "sudo echtbot stoppen" "status-echt; id" "cat $ETC/schluessel.env" "daten-echt /etc" "alles_verkaufen"; do
    darf_nicht "darf nur nachsehen" fern lesen "$versuch"
  done
  muss test "$(prozess)" = "$pid"
  bash "$HIER/server/uebungsbot.sh" lesezugang_weg
}

p_waechter() {          # Der Wächter: „starten“ schaltet ihn ein. Solange der Bot arbeitet, rückt der Alarm weiter, und nichts klingelt. „stoppen“ sagt ihn ab
  mit_ntfy "2027-01-05 10:00"                                # ein Dienstag
  zeigt "Wächter: Der Alarm steht auf Di 05.01. um 11:0" bot starten
  muss test "$(systemctl is-enabled tradebot-echt-waechter.timer) $(systemctl is-active tradebot-echt-waechter.timer)" = "enabled active"
  zeitraffer "2027-01-05 "{10:30,11:00,11:30,12:00,12:30,13:00,13:30,14:00,14:30,15:00,15:30,16:00,16:30,17:00,17:30,18:20,20:00} "2027-01-06 "{00:30,06:30,08:15,09:00} | tee $W/tag.txt
  muss test "$(grep -cE "Alarm in (59|60) Minuten, auf dem Handy: $" $W/tag.txt)" -ge 15      # im Handel jedes Mal eine Stunde
  muss test -z "$(handy)"
  sudo systemctl stop tradebot-echt tradebot-echt-waechter.timer      # der Server startet neu
  es_ist "2027-01-06 09:12"
  sudo systemctl start tradebot-echt tradebot-echt-waechter.timer
  warten_bis 90 bot status; nachsehen
  ruhe
  zeigt "Wächter: Kein Alarm gestellt, denn der Bot ist mit Absicht aus" bot stoppen
  muss test "$(alarm_in)" = -
  zeitraffer "2027-01-06 12:00" "2027-01-07 12:00"
  muss test "$(handy) $(alarm_in)" = " -"
}

p_waechter_ohne() {     # Ohne PUSH_URL gibt es keinen Alarm, und das steht deutlich im Status. Sobald sie eingetragen ist, gilt sie
  grund
  zeigt "Wächter: KEIN ALARM GESTELLT, denn PUSH_URL fehlt" bot starten
  zeigt "Stirbt der Server, merkt es niemand" bot status
  muss test "$(ntfy stand)" = '{"handy": [], "geplant": {}, "heute": 0, "stoerung": ""}'
  bot stoppen
  zeigt "Eingetragen" bot schluessel <<<"$ZUGANG"$'\n'"PUSH_URL=https://ntfy.sh/$THEMA"
  zeigt "und rückt weiter, solange der Bot arbeitet" bot starten
}

p_waechter_tot() {      # Der Dienst ist tot, danach der ganze Server: genau ein Alarm zur richtigen Zeit, auch wenn hier gar nichts mehr läuft. Danach genau eine Entwarnung
  mit_ntfy "2027-01-05 10:00"; starten
  sudo systemctl stop tradebot-echt                          # an echtbot.sh vorbei: Er soll laufen, tut es aber nicht
  nachsehen
  darf_nicht "Wächter: KEIN LEBENSZEICHEN vom Bot. Der Alarm kommt Di 05.01. um 11:0" bot status
  es_ist "2027-01-05 10:55"; muss test -z "$(handy)"
  es_ist "2027-01-05 11:03"; muss test "$(handy)" = ALARM
  zeitraffer "2027-01-05 "{11:05,12:30,14:30,21:00} "2027-01-06 "{03:00,09:00}
  darf_nicht "Der Alarm ging schon aufs Handy" bot status
  muss test "$(handy) $(alarm_in)" = "ALARM -"
  sudo systemctl start tradebot-echt; warten_bis 90 bot status
  zeitraffer "2027-01-06 "{09:05,09:10,09:40}
  muss test "$(handy)" = "ALARM ENTWARNUNG"
  sudo systemctl stop tradebot-echt tradebot-echt-waechter.timer      # jetzt ist der ganze Server tot
  es_ist "2027-01-06 10:42"; muss test "$(handy)" = "ALARM ENTWARNUNG ALARM"
  sudo systemctl start tradebot-echt tradebot-echt-waechter.timer; warten_bis 90 bot status; nachsehen
  muss test "$(handy)" = "ALARM ENTWARNUNG ALARM ENTWARNUNG"
  ntfy stand
}

p_waechter_schleife() { # Der Bot stürzt immer wieder ab und schafft dazwischen jedes Mal einen Durchlauf: Das sind keine Lebenszeichen. Ein einzelner Absturz löst aber nichts aus
  mit_ntfy "2027-01-05 10:00"; starten
  sturz() {             # systemd wartet vor jedem Neustart länger: 15 s, 28 s, 51 s, 95 s
    local alt; alt=$(prozess); sudo kill -9 "$alt"; sleep 1
    warten_bis 150 bot status; muss test "$(prozess)" != "$alt"
  }
  sturz; zeitraffer "2027-01-05 10:10"
  zeigt "Uhr abgestürzt und neu gestartet. Hält er jetzt 30 Minuten durch, ist es gut. Der Alarm steht auf Di 05.01. um 1" bot status
  zeigt "ABGESTÜRZT, code=killed" bot status
  zeitraffer "2027-01-05 10:41"; ruhe
  sturz; zeitraffer "2027-01-05 10:50"
  sturz; zeitraffer "2027-01-05 11:15"
  sturz; zeitraffer "2027-01-05 11:42"
  zeigt "Der Alarm ging schon aufs Handy" bot status         # Rückgabewert 0: Gerade läuft er ja
  muss test "$(handy)" = ALARM
  sudo systemctl restart tradebot-echt; warten_bis 90 bot status      # jetzt startet ihn ein Mensch, und dann zählt er gleich wieder
  zeitraffer "2027-01-05 11:45"
  muss test "$(handy)" = "ALARM ENTWARNUNG"
}

p_waechter_nacht() {    # Nachts klingelt nichts, auch nicht, wenn in dieser Nacht die Uhr umgestellt wird. An einem Feiertag ist die Frist länger
  mit_ntfy "2027-01-05 10:00"; starten
  soll() {              # $1 = jetzt, $2 = in so vielen Minuten klingelt es, wenn ab jetzt nichts mehr kommt. Was vorher war, zählt nicht
    es_ist "$1"; ntfy neu >/dev/null; sudo rm -f /var/lib/tradebot-echt-waechter/zettel.json; nachsehen
    echo "$1: Alarm in $(alarm_in) Minuten"; muss test "$(alarm_in)" = "$2"
  }
  soll "2027-01-05 21:00" 615                                # morgen um 7:15 Uhr
  soll "2027-10-30 21:00" 675                                # auch, aber in dieser Nacht gibt es eine Stunde zweimal
  soll "2027-03-26 10:00" 180                                # Karfreitag
  soll "2027-03-30 10:00" 60                                 # der Dienstag nach Ostern
  soll "2027-03-27 21:00" 555                                # in dieser Nacht fehlt eine Stunde. Und jetzt stirbt der Server wirklich
  sudo systemctl stop tradebot-echt tradebot-echt-waechter.timer
  es_ist "2027-03-28 07:13"; muss test -z "$(handy)"
  es_ist "2027-03-28 07:16"; muss test "$(handy)" = ALARM
}

p_waechter_haengt() {   # Der Dienst läuft, antwortet aber nicht. Danach lauscht auf seinem Port ein fremdes Programm: Das gilt nicht als Lebenszeichen und bekommt kein Passwort
  mit_ntfy "2027-01-05 10:00"; starten
  sudo kill -STOP "$(prozess)"
  nachsehen
  darf_nicht "Wächter: KEIN LEBENSZEICHEN vom Bot" bot status
  es_ist "2027-01-05 11:03"; muss test "$(handy)" = ALARM
  sudo kill -CONT "$(prozess)"; warten_bis 90 bot status; nachsehen
  muss test "$(handy)" = "ALARM ENTWARNUNG"
  sudo systemctl stop tradebot-echt
  python3 -u -m http.server 8011 --bind 127.0.0.1 >$W/fremd.txt 2>&1 & local fremd=$!
  warten_bis 10 lauscht
  nachsehen
  kill $fremd; cat $W/fremd.txt; if grep -q GET $W/fremd.txt; then echo "DER WÄCHTER FRAGT EIN FREMDES PROGRAMM"; false; fi
  muss sudo grep -q "KEIN LEBENSZEICHEN" /var/lib/tradebot-echt-waechter/zettel.json
}

p_waechter_fehler() {   # Trading 212 antwortet nur mit Fehlern: Der Bot lebt, also kein Alarm. Am Wochenende stört das niemanden, am Montag kommt dann eine eigene Meldung
  mit_ntfy "2027-01-08 18:00"; starten                       # ein Freitag nach dem Handel
  steuern "stoerung?code=503"; warten_bis 200 status_sagt "Letzter Fehler"
  nachsehen
  darf_nicht "Er meldet aber seit Fr 08.01. um 18:" bot status
  zeitraffer "2027-01-08 20:00" "2027-01-09 "{06:30,08:30,11:00,13:30,16:00,18:30,20:00} "2027-01-10 "{06:30,08:30,11:00,13:30,16:00,18:30,20:00} "2027-01-11 "{06:30,08:10,08:28}
  muss test -z "$(handy)"
  zeitraffer "2027-01-11 "{08:31,08:40,09:20,10:00}
  muss test "$(handy)" = FEHLER
  darf_nicht "Das ging schon aufs Handy" bot status
  steuern stoerung; warten_bis 90 bot status
  zeitraffer "2027-01-11 "{10:05,10:10}
  muss test "$(handy)" = "FEHLER ENTWARNUNG"
  ntfy stand
}

p_waechter_ntfy() {     # ntfy antwortet mit Fehlern, mit Unsinn oder gar nicht, dann ist das Netz weg: Den Bot stört das nicht, und die geheime Adresse steht nirgends
  mit_ntfy "2027-01-05 10:00"
  (while :; do ps -eo args; sleep 0.05; done > $W/ps.txt) & local spion=$!          # schreibt die Prozessliste mit
  ntfy "stoerung?art=500"; zeigt "Wächter: KEIN VERLASS AUF DEN ALARM" bot starten      # Rückgabewert 0: Der Bot selbst arbeitet ja
  ntfy stoerung; zeitraffer "2027-01-05 10:05"
  local alt art nr=0; alt=$(prozess)
  for art in 429 500 kaputt stumm; do
    ntfy "stoerung?art=$art"; zeitraffer "2027-01-05 1$nr:20"
    zeigt "ntfy macht gerade nicht mit" bot status
    ntfy stoerung; zeitraffer "2027-01-05 1$nr:40"
    zeigt "und rückt weiter" bot status; muss test "$(alarm_in)" -ge 58       # und er liegt wirklich dort
    nr=$((nr + 1)); zeitraffer "2027-01-05 1$nr:00"
  done
  muss test -z "$(handy)"
  sudo ip addr del $NTFY/32 dev lo                           # Netz weg, und zwar zu lange: Jetzt kommt der Alarm, obwohl der Bot lebt. Das kann ntfy nicht wissen
  es_ist "2027-01-05 14:20"; nachsehen
  zeigt "ntfy macht gerade nicht mit (keine Verbindung" bot status
  es_ist "2027-01-05 15:02"; muss test "$(handy)" = ALARM
  sudo ip addr add $NTFY/32 dev lo
  nachsehen; muss test "$(handy)" = "ALARM ENTWARNUNG"
  muss test "$(prozess) $(orders orders)" = "$alt 0"
  ntfy "stoerung?art=503"                                    # auch „stoppen“ geht, und abgesagt wird, sobald ntfy wieder mitmacht
  zeigt "denn ntfy macht gerade nicht mit (HTTP 503)" bot stoppen
  muss test "$(alarm_in)" -gt 0
  ntfy stoerung; zeitraffer "2027-01-05 15:25"; muss test "$(handy) $(alarm_in)" = "ALARM ENTWARNUNG -"
  kill $spion; wait $spion 2>/dev/null || true
  sudo journalctl --no-pager -o cat > $W/journal.txt; sudo cat /var/lib/tradebot-echt-waechter/zettel.json | tee $W/zettel.txt
  muss grep -q "waechter.py nachsehen echt" $W/ps.txt        # die Liste ist nicht leer
  local was; for was in ps.txt journal.txt zettel.txt; do if grep -aq "$THEMA" $W/$was; then echo "DIE GEHEIME ADRESSE STEHT IN $was"; false; fi; done
}

p_waechter_absicht() {  # Was jemand mit Absicht tut, löst keinen Alarm aus: scharf, entschaerfen, der Kill-Switch im Dashboard, alles_verkaufen
  mit_ntfy "2027-01-05 10:00"; starten
  es_ist "2027-01-05 10:20"; scharf_gehen; ruhe
  es_ist "2027-01-05 10:40"; zeigt "Entschärft" bot entschaerfen; ruhe
  curl -fsS -u "echtbot:$PASSWORT" -H "Content-Type: application/json" -d '{"liquidate_all": false}' http://127.0.0.1:8011/api/kill; echo
  zeitraffer "2027-01-05 "{10:45,12:00} "2027-01-06 12:00"
  muss test "$(handy) $(alarm_in)" = " -"
  muss status_sagt "Wächter: Kein Alarm gestellt, denn der Bot ist mit Absicht aus"
  curl -fsS -u "echtbot:$PASSWORT" -X POST http://127.0.0.1:8011/api/start; echo
  warten_bis 90 bot status; nachsehen; ruhe
  zeigt "Erledigt. Der Bot ist aus" bot alles_verkaufen
  zeitraffer "2027-01-06 "{12:05,14:00}                      # spätestens nach fünf Minuten sagt der Zeitgeber ab
  muss test "$(handy) $(alarm_in)" = " -"
}

p_waechter_update() {   # Eine neue Fassung bringt auch ihren Wächter mit. Ob sie läuft oder nicht: kein Alarm
  mit_ntfy "2027-01-05 10:00"; starten
  es_ist "2027-01-05 10:20"; zeigt "Läuft mit ${GUT:0:7}" bot aktualisieren "$GUT"
  muss grep -q "# auch diese" /etc/systemd/system/tradebot-echt-waechter.timer
  ruhe
  es_ist "2027-01-05 10:40"; darf_nicht "Zurückgenommen. Es läuft wieder ${GUT:0:7}" bot aktualisieren "$KAPUTT"
  ruhe
}

p_waechter_zeitgeber() { # Der Zeitgeber weckt ihn wirklich alle fünf Minuten, ohne dass jemand etwas tut. Ins Protokoll kommt dabei nur, was er selbst sagt
  local seit; seit=$(date +%s)
  mit_ntfy "2027-01-05 10:00"; starten
  es_ist "2027-01-05 10:20"; muss test "$(alarm_in)" -lt 45
  warten_bis 330 eval 'test "$(alarm_in)" -gt 50'
  sudo journalctl --sync; sudo journalctl -u tradebot-echt-waechter --since "@$seit" -o cat --no-pager -q | tee $W/waechter.txt
  muss test "$(wc -l < $W/waechter.txt)" -ge 2
  if grep -v "^Der Alarm steht auf" $W/waechter.txt; then echo "ZU VIEL IM PROTOKOLL"; false; fi
}

p_waechter_darf() {     # Was könnte ein Programm an seiner Stelle anstellen? Nichts ändern, was dem Bot gehört, und keinen Schlüssel sehen. Stürzt er ab oder hängt er, läuft der Bot weiter
  mit_ntfy "2027-01-05 10:00"; starten
  local alt; alt=$(prozess)
  sudo tee $ZIEL/server/waechter.py >/dev/null <<'EOF'
import os, pathlib
aus, bot, etc = ["UMGEBUNG " + " ".join(sorted(os.environ))], "/opt/tradebot-echt/bot", "/etc/tradebot-echt"
for ziel in (f"{bot}/data/neu", f"{bot}/data/journal.db", f"{bot}/data/schalter.json", f"{bot}/settings.local.json", f"{bot}/server/waechter.py", f"{etc}/neu"):
    try:
        open(ziel, "a").close()
        aus.append(f"DARF SCHREIBEN: {ziel}")
    except OSError as e:
        aus.append(f"{ziel}: {e.strerror}")
try:
    open(f"{etc}/schluessel.env").close()
    aus.append("DARF LESEN: schluessel.env")
except OSError as e:
    aus.append(f"schluessel.env: {e.strerror}")
pathlib.Path("/var/lib/tradebot-echt-waechter/bericht.txt").write_text("\n".join(aus) + "\n")
EOF
  nachsehen; sudo cat /var/lib/tradebot-echt-waechter/bericht.txt | tee $W/bericht.txt
  muss grep -q "^UMGEBUNG .*DASHBOARD_PASSWORD.*PUSH_URL" $W/bericht.txt
  if grep -E "T212|ENABLE_LIVE|DARF" $W/bericht.txt; then echo "DER WÄCHTER DARF ZU VIEL"; false; fi
  echo 'raise SystemExit("abgestürzt")' | sudo tee $ZIEL/server/waechter.py >/dev/null
  nachsehen; zeigt "Wächter: KEIN ALARM GESTELLT, er läuft nicht" bot status      # Rückgabewert 0: Der Bot arbeitet
  echo 'import time; time.sleep(1000)' | sudo tee $ZIEL/server/waechter.py >/dev/null
  local anfang=$SECONDS; nachsehen                           # systemd beendet ihn nach einer Minute
  muss test $((SECONDS - anfang)) -le 70
  muss test "$(prozess) $(zustand)" = "$alt active enabled"
}

entfernen() {           # Dienst, Schlüssel und Ordner sind danach weg, das Journal liegt noch im Papierkorb. Dann noch einmal einrichten
  mit_ntfy "2027-01-05 10:00"; bestand; starten; scharf_gehen
  darf_nicht "Erst: alles_verkaufen" bot entfernen
  muss test "$(zustand) $(stufe)" = "active enabled true"
  muss test "$(alarm_in)" -gt 50                             # nichts geändert heißt auch: Der Wächter passt weiter auf
  sudo cp -p $ETC/schluessel.env $ETC/schluessel.env.neu     # ein Rest, wie nach einem Stromausfall beim Eintragen: Auch dieser Schlüssel muss weg
  zeigt "Dem Bot gehört noch etwas in SXRVd_EQ" bot entfernen STUECKE-BLEIBEN-LIEGEN
  muss test "$(handy) $(alarm_in)" = " -"
  muss test "$(systemctl is-active tradebot-echt-waechter.timer || true)" = inactive
  muss test ! -e /etc/systemd/system/tradebot-echt-waechter.timer
  muss test ! -e /etc/systemd/system/tradebot-echt-waechter.service
  muss test ! -e /var/lib/tradebot-echt-waechter
  muss sudo test ! -e $ZIEL
  muss test ! -e $ETC
  muss test ! -e $DIENSTDATEI
  muss test ! -L /usr/local/sbin/echtbot
  muss sudo sh -c "test -f $BASIS/papierkorb/bot-*/data/journal.db"
  muss test -z "$(sudo grep -rl echt-geheim --exclude-dir=server $BASIS || true)"
  muss test "$(sudo stat -c '%a %U' $BASIS/papierkorb)" = "2700 root"
  darf_nicht "nicht eingerichtet" bot entfernen
  sudo mkdir -m 2750 $ETC; sudo touch $ETC/{bestaetigt,erstmals-scharf}                 # Reste, wie nach einem Stromausfall beim letzten Schritt von „entfernen“
  zeigt "Eingerichtet in" bot einrichten "$GUT"
  muss sudo test ! -e $ETC/bestaetigt -a ! -e $ETC/erstmals-scharf
  muss sudo test ! -e $ZIEL/data/journal.db                  # fängt bei null an
  darf_nicht "Zugangsdaten fehlen" bot starten
}

p_verlauf_bleibt() {     # Räumt git beim Übungs-Bot auf, müssen die Tage weiter zählen, auch wenn dieselbe Fassung dort seit Wochen liegt
  local log klon vorher
  log=$(als tradebot git -C $UEBUNG rev-parse --path-format=absolute --git-path logs/HEAD); klon=$(als tradebot git -C $UEBUNG rev-parse --path-format=absolute --git-common-dir)
  als tradebot cp "$log" "$log.sicher"
  printf '%040d %s Probe <probe@example.invalid> %s +0000\tProbe\n' 0 "$START" "$(($(date +%s) - 35 * 86400))" | als tradebot tee "$log" >/dev/null
  vorher=$(bot pruefen | grep "Mit diesem Handelscode")
  als tradebot git --git-dir="$klon" gc --quiet
  muss test "$(bot pruefen | grep "Mit diesem Handelscode")" = "$vorher"
  als tradebot mv "$log.sicher" "$log"
}

uebung_ungestoert() {   # Der Übungs-Bot lief die ganze Zeit weiter: derselbe Prozess, dieselben Dateien, und er fragt noch Trading 212
  muss test "$(prozess tradebot-uebung) $(systemctl show -p NRestarts --value tradebot-uebung)" = "$UEBUNG_PID 0"
  muss diff $W/uebung.vorher <(uebung_summe)
  local vorher; vorher=$(anfragen demo); sleep 25; muss test "$(anfragen demo)" -gt "$vorher"
  bash "$HIER/server/uebungsbot.sh" status
}

# ---------------------------------------------------------------- Ablauf
if [ "${1:-}" = fall ]; then
  trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
  "$2"
  exit
fi

aufbauen
if [ "${1:-}" = fehler ]; then . "$HIER/server/probe_echt_fehler.sh"; exit; fi

faelle=$*
if [ -n "$faelle" ]; then einrichten test_swing; else einrichten ""; faelle=$(sed -n 's/^\(p_[a-z_]*\)() {.*/\1/p' "$PROBE"); fi
schlecht=()
mangel() { echo "MANGEL: $1"; schlecht+=("$1"); }
for fall in $faelle entfernen uebung_ungestoert; do
  schritt "$fall: $(sed -n "s/^$fall() { *# //p" "$PROBE")"
  if ! timeout 900 bash "$PROBE" fall "$fall"; then
    mangel "$fall ist gescheitert"
    echo "--- das Ende seines Protokolls:"
    sudo journalctl -u tradebot-echt -n 40 --no-pager -o cat || true
    tail -15 /tmp/t212.log
    sudo journalctl -u tradebot-echt-waechter -n 15 --no-pager -o cat || true
    tail -15 /tmp/ntfy.log
  fi
  rest=$(sudo git -C $ZIEL status --porcelain | grep '^??' || true)                 # neue Dateien im Ordner des Bots sperren jedes spätere Update
  if [ -n "$rest" ]; then mangel "$fall ließ etwas liegen: $rest"; sudo git -C $ZIEL clean -fdq; fi
  if [ "$(prozess tradebot-uebung)" != "$UEBUNG_PID" ]; then mangel "Der Übungs-Bot wurde bei $fall gestört"; fi
done

echo
if [ ${#schlecht[@]} != 0 ]; then printf 'GESCHEITERT: %s\n' "${schlecht[@]}"; exit 1; fi
echo "PROBE BESTANDEN"
