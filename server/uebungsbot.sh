#!/bin/bash
# Übungs-Bot auf dem Server einrichten und bedienen. Nur Spielgeld: das Übungskonto von Trading 212.
#
# Läuft AUF dem Server, als Benutzer mit sudo (oli). Aufruf:   bash uebungsbot.sh BEFEHL
#
#   pruefen                 Nur ansehen: Platz, Speicher, Uhr, vorhandene Dienste, Stand des Übungs-Bots.
#   einrichten COMMIT       Fassung holen und testen, Ordner und Dienst anlegen. Startet nichts.
#   schluessel < DATEI      Zugangsdaten des Übungskontos eintragen. Sie kommen aus der Eingabe und erscheinen nirgends.
#   einspielen < DATEI.tar  data/ von einem anderen Rechner übernehmen (Journal usw.). Dort muss der Bot vorher aus sein.
#   starten                 Dienst einschalten (auch nach Neustarts des Servers) und auf den ersten Durchlauf warten.
#   status                  Wie geht es ihm?
#   stoppen                 Dienst ausschalten. Offene Positionen bleiben, wie sie sind.
#   aktualisieren COMMIT    Neue Fassung erst daneben testen, dann umschalten. Läuft sie nicht, zurück zur alten.
#   entfernen               Dienst abmelden, Ordner nach /opt/tradebot/papierkorb verschieben. Löscht nichts.
#   lesezugang < DATEI.pub  Einen eigenen SSH-Schlüssel eintragen, der nur nachsehen darf (nur_lesen.sh: status, daten).
#   lesezugang_weg          Diesen Schlüssel wieder austragen.
#   plan < DATEI.csv        Fahrplan für den Übungslauf: Einsatz umstellen und Störungen zu festen Zeiten (uebung_plan.py). Ersetzt den bisherigen.
#   plan_weg                Den Fahrplan abstellen. Was er schon gemacht hat, bleibt, wie es ist.
#   waechter                Den Wächter einschalten (waechter.py): Gibt der Bot kein Lebenszeichen mehr, kommt ein Alarm aufs Handy.
#   waechter_weg            Den Wächter wieder abschalten.
#
# COMMIT muss in main stehen. Für eine Fassung, die noch nicht gemergt ist, „ungemergt“ dahinter schreiben.
# Den vorhandenen Bot (Dienst tradebot) und die Papier-Simulation (tradebot-sim) fasst dieses Skript nicht an.
set -Eeuo pipefail
trap 'echo "ABBRUCH in Zeile $LINENO" >&2' ERR
SKRIPT=$(readlink -f "${BASH_SOURCE[0]}")
cd /                                    # der Benutzer tradebot darf nicht in jeden Ordner sehen

BASIS=/opt/tradebot
HAUPTKLON=$BASIS/trading212-bot         # gehört dem vorhandenen Bot. Von hier kommt nur die Adresse des Projekts bei GitHub
KLON=$BASIS/uebungsbot-klon             # eigener Klon, nur zum Holen neuer Fassungen
ZIEL=$BASIS/uebungsbot                  # der Übungs-Bot: Code, .env, data/
PAKETE=$BASIS/uebungsbot-pakete         # Python-Umgebungen, eine je Fassung der requirements.txt. „aktuell“ zeigt auf die benutzte
PRUEFORDNER=$BASIS/uebungsbot-pruefung  # nur kurz da, während eine neue Fassung getestet wird
KORB=$BASIS/papierkorb
DIENST=tradebot-uebung
BENUTZER=tradebot
LESEN=/usr/local/sbin/uebungsbot-lesen  # hier liegt nur_lesen.sh, wenn es einen Lesezugang gibt. Gehört root, der Bot kann es nicht ändern
PLAN=tradebot-uebung-plan               # Dienst und Zeitgeber des Fahrplans. Er selbst liegt in /etc/$PLAN.csv
PLANSKRIPT=/usr/local/sbin/uebungsbot-plan                # hier liegt uebung_plan.py. Gehört root, der Bot kann es nicht ändern
WAECHTER=tradebot-uebung-waechter       # Dienst und Zeitgeber des Wächters
WAECHTERSKRIPT=/usr/local/sbin/uebungsbot-waechter        # hier liegt waechter.py. Gehört root, der Bot kann es nicht ändern
WARTEN=180                              # so viele Sekunden darf der erste Durchlauf nach einem Start brauchen
TESTS="test_engine_paths test_swing test_haertung test_kalender test_etf_modus test_etf_befunde test_not_aus"
if [ "${GITHUB_ACTIONS:-}" = true ]; then WARTEN=${PROBE_WARTEN:-$WARTEN}; TESTS=${PROBE_TESTS:-$TESTS}; fi      # nur für probe.sh

sag()  { echo "$(date +%H:%M:%S) $*" >&2 || true; }
stop() { trap - ERR; echo "ABBRUCH: $*" >&2 || true; exit 1; }
als()  { sudo -H -u "$BENUTZER" "$@"; }                                     # als Benutzer des Bots
bot_python() { als env -C "$ZIEL" PYTHONIOENCODING=utf-8 "$PAKETE/aktuell/bin/python" "$@"; }
da()   { sudo test -f "$ZIEL/settings.local.json" || stop "Der Übungs-Bot ist nicht eingerichtet. Erst: einrichten COMMIT"; }
still() {                               # führt einen Befehl aus und zeigt seine Ausgabe erst danach, und nur bei einem Fehler. Ohne das
  local aus                             # schreibt git in eine abgerissene Verbindung und stirbt daran, mitten im Umschalten
  if aus=$("$@" 2>&1); then return 0; fi
  sag "$aus"
  return 1
}
laeuft() {                              # auch „wartet gerade auf den nächsten Startversuch“ zählt als laufend
  case "$(systemctl show -p ActiveState --value "$DIENST")" in active|activating|reloading|deactivating) return 0 ;; esac
  return 1
}

# Die nächsten drei geben ein Ergebnis aus und werden deshalb als x=$(...) aufgerufen. Dort bricht bash bei Fehlern nicht von
# selbst ab, darum steht hinter jedem Schritt, was bei einem Fehler passiert.
commit_holen() {                        # $1 = Commit, $2 = „ungemergt“ oder nichts. Gibt den vollen Namen des Commits aus
  local voll adresse
  if ! sudo test -d "$KLON"; then
    adresse=$(als git -C "$HAUPTKLON" remote get-url origin) || stop "Adresse des Projekts bei GitHub nicht gefunden"
    als git clone --quiet --no-checkout "$adresse" "$KLON" || stop "GitHub nicht erreichbar"
  fi
  # echtbot.sh liest aus dem Verlauf von git, seit wann welche Fassung hier liegt. Beim Aufräumen (git gc) verschwände er schon nach 30 Tagen
  als git -C "$KLON" config gc.reflogExpire never && als git -C "$KLON" config gc.reflogExpireUnreachable never || stop "$KLON lässt sich nicht ändern"
  als git -C "$KLON" fetch --quiet --prune origin || stop "GitHub nicht erreichbar"
  voll=$(als git -C "$KLON" rev-parse --verify --quiet "$1^{commit}") || stop "Commit $1 gibt es nicht"
  if ! als git -C "$KLON" merge-base --is-ancestor "$voll" origin/main; then
    [ "${2:-}" = ungemergt ] || stop "Commit $1 steht noch nicht in main. Soll er trotzdem laufen: „ungemergt“ dahinter schreiben"
    [ -n "$(als git -C "$KLON" branch -r --contains "$voll")" ] || stop "Commit $1 liegt auf keinem Zweig bei GitHub"
  fi
  als git -C "$KLON" cat-file -e "$voll:server/$DIENST.service" 2>/dev/null || stop "Commit $1 ist älter als dieses Skript"
  echo "$voll"
}

umgebung() {                            # $1 = Ordner mit requirements.txt. Gibt die passende Python-Umgebung aus, legt sie beim ersten Mal an
  # Gleiche requirements.txt, gleiche Umgebung: Beim Zurückgehen gelten also wieder genau die alten Pakete. Manche Versionen sind in
  # der Datei nur eingegrenzt (yfinance, pydantic). Dann gilt die, die beim Anlegen aktuell war.
  local name ort
  name=$(als sha256sum "$1/requirements.txt" | cut -c1-12) && ort=$PAKETE/$name || stop "requirements.txt fehlt"
  if ! sudo test -f "$ort/fertig"; then
    sag "Python-Pakete holen (Umgebung $name)"
    { als mkdir -p "$PAKETE" && als python3.12 -m venv --clear "$ort" &&
      als "$ort/bin/python" -m pip install --quiet --disable-pip-version-check -r "$1/requirements.txt" >&2 &&
      als touch "$ort/fertig"; } || stop "Die Python-Pakete ließen sich nicht holen. Am Übungs-Bot wurde nichts geändert."
  fi
  echo "$ort"
}

vorbereiten() {                         # $1 = voller Commit. Holt seine Pakete, testet ihn in einem eigenen Ordner, gibt seine Python-Umgebung aus
  local ort t aus
  pruefordner_weg || stop "$PRUEFORDNER lässt sich nicht wegräumen"
  als git -C "$KLON" worktree add --quiet --detach "$PRUEFORDNER" "$1" >&2 || stop "$PRUEFORDNER lässt sich nicht anlegen"
  ort=$(umgebung "$PRUEFORDNER") || exit 1
  aus=$(mktemp)
  als mkdir "$PRUEFORDNER/wegwerf" || stop "$PRUEFORDNER/wegwerf lässt sich nicht anlegen"
  for t in $TESTS; do                   # die Tests benutzen Wegwerf-Ordner, nie data/, und kein Konto. Sie verschwinden mit dem Prüfordner
    if als env -C "$PRUEFORDNER" TMPDIR="$PRUEFORDNER/wegwerf" PYTHONIOENCODING=utf-8 "$ort/bin/python" -W ignore "tests/$t.py" >"$aus" 2>&1; then
      sag "Test $t grün"
    else
      tail -25 "$aus" >&2; rm -f "$aus"; stop "Test $t ist rot. Am Übungs-Bot wurde nichts geändert."
    fi
  done
  rm -f "$aus"
  pruefordner_weg || stop "$PRUEFORDNER lässt sich nicht wegräumen"
  echo "$ort"
}

pruefordner_weg() {
  if sudo test -e "$PRUEFORDNER"; then als git -C "$KLON" worktree remove --force "$PRUEFORDNER" >&2; fi
}

dienst_anmelden() {                     # die Dienst-Datei kommt immer aus der Fassung, die gerade im Ordner liegt
  sudo install -m 644 "$ZIEL/server/$DIENST.service" "/etc/systemd/system/$DIENST.service" && sudo systemctl daemon-reload
}

umschalten() {                          # $1 = Commit, $2 = seine Python-Umgebung. Der Dienst muss stehen. Braucht kein Netz
  als git -C "$ZIEL" checkout --quiet --detach "$1" && als ln -sfn "$2" "$PAKETE/aktuell" && dienst_anmelden
}

hochfahren() {                          # startet und wartet auf einen Durchlauf ohne Fehler
  sudo systemctl reset-failed "$DIENST" 2>/dev/null || true
  sudo systemctl start "$DIENST" || return 1
  local ende=$((SECONDS + WARTEN))
  while (( SECONDS < ende )); do
    if bot_python server/uebung_status.py 0 >/dev/null 2>&1; then waechter_gleich; return 0; fi
    sleep 5
  done
  return 1
}

in_den_korb() {                         # $1 = Name. Gibt einen Platz im Papierkorb aus, den es noch nicht gibt
  als mkdir -p "$KORB"
  local platz nr=1
  platz="$KORB/$1-$(date +%Y%m%d-%H%M%S)"
  while sudo test -e "$platz"; do nr=$((nr + 1)); platz="${platz%_*}_$nr"; done
  echo "$platz"
}

protokoll() { sudo journalctl -u "$DIENST" -n "${1:-25}" --no-pager -o cat || true; }

pruefen() {
  echo "System:   $(. /etc/os-release; echo "$PRETTY_NAME"), $(nproc) Kerne, $(python3.12 --version), systemd $(systemctl --version | awk 'NR==1{print $2}')"
  echo "Speicher: $(free -h | awk 'NR==2{print $7 " von " $2 " frei"}'), Platte: $(df -h /opt | awk 'NR==2{print $4 " von " $2 " frei"}')"
  echo "Uhr:      $(date), abgeglichen: $(timedatectl show -p NTPSynchronized --value)"
  echo "Dienste:"
  systemctl list-units --all --plain --no-legend 'tradebot*' | sed 's/^/  /'
  echo "Vorhandener Bot: $(als git -C "$HAUPTKLON" log -1 --format='%h %cs %s')"
  echo "Port 8010: $(ss -Hltn 'sport = :8010' | grep -q . && echo belegt || echo frei)"
  if sudo test -d "$PAKETE"; then echo "Python-Umgebungen des Übungs-Bots: $(sudo du -sh "$PAKETE" | cut -f1)"; fi
  if sudo test -d "$ZIEL"; then status; else echo "Übungs-Bot: nicht eingerichtet"; fi
}

einrichten() {
  [ $# -ge 1 ] || stop "Aufruf: einrichten COMMIT"
  if sudo test -e "$ZIEL"; then stop "$ZIEL gibt es schon. Neue Fassung: aktualisieren COMMIT. Neu anfangen: entfernen"; fi
  local voll pakete
  voll=$(commit_holen "$@") || exit 1
  sag "Teste Fassung ${voll:0:7}"
  pakete=$(vorbereiten "$voll") || exit 1
  als git -C "$KLON" worktree add --quiet --detach "$ZIEL" "$voll"
  als ln -sfn "$pakete" "$PAKETE/aktuell"
  dienst_anmelden
  # Nur die Abweichungen dieses Rechners. Alles andere kommt aus settings.json.
  echo '{"strategy_mode": "etf", "etf_taktik": "h1_bremse", "etf_einsatz_pct": 50.0, "auto_start": true}' |
    als tee "$ZIEL/settings.local.json" >/dev/null
  sag "Eingerichtet in $ZIEL. Es läuft noch nichts. Weiter mit: schluessel, dann starten"
}

schluessel() {
  da
  [ ! -t 0 ] || stop "Die Zugangsdaten kommen aus der Eingabe: schluessel < DATEI"
  local inhalt name probe=$ZIEL/.env.probe
  inhalt=$(tr -d '\r')
  for name in T212_ENVIRONMENT T212_API_KEY T212_API_SECRET; do             # doppelt wäre gefährlich: Dann gilt die letzte Zeile
    [ "$(grep -cE "^[[:space:]]*(export[[:space:]]+)?${name}[[:space:]]*=" <<<"$inhalt")" = 1 ] ||
      stop "$name muss genau einmal in der Datei stehen. Nichts eingetragen."
  done
  grep -qiE "^T212_ENVIRONMENT=[\"']?practice[\"']?[[:space:]]*$" <<<"$inhalt" ||
    stop "In der Datei steht nicht T212_ENVIRONMENT=practice. Nichts eingetragen."
  sudo install -m 600 -o "$BENUTZER" -g "$BENUTZER" /dev/stdin "$probe" <<<"$inhalt"
  if ! bot_python server/pruefe_uebung.py "$probe"; then
    als rm -f "$probe"
    stop "Mit diesen Angaben startet der Bot nicht (Grund darüber). Nichts eingetragen."
  fi
  if sudo test -f "$ZIEL/.env"; then als mv "$ZIEL/.env" "$(in_den_korb env)"; fi
  als mv "$probe" "$ZIEL/.env"
  sag "Eingetragen. Gilt ab dem nächsten Start."
}

einspielen() {
  da
  if laeuft; then stop "Der Übungs-Bot läuft. Erst: stoppen"; fi
  [ ! -t 0 ] || stop "Die Daten kommen aus der Eingabe: einspielen < DATEI.tar"
  local alt befund
  if sudo test -d "$ZIEL/data"; then alt=$(in_den_korb data); als mv "$ZIEL/data" "$alt"; sag "Die bisherigen Daten liegen in $alt"; fi
  als mkdir "$ZIEL/data"
  als tar -x -f - -C "$ZIEL/data" --no-same-owner --no-same-permissions
  befund=$(bot_python 2>/dev/null -c "import sqlite3; d = sqlite3.connect('file:data/journal.db?mode=ro', uri=True); print(d.execute('pragma integrity_check').fetchone()[0], d.execute('select count(*) from trades').fetchone()[0])") || befund="nicht lesbar"
  [ "${befund% *}" = ok ] || stop "Das Journal ist nicht heil angekommen ($befund). Bitte noch einmal einspielen."
  sag "Übernommen, Journal in Ordnung (${befund#* } Einträge)"
}

starten() {
  da
  sudo test -f "$ZIEL/.env" || stop "Zugangsdaten fehlen. Erst: schluessel < DATEI"
  sag "Achtung: Der Übungs-Bot darf nur an EINER Stelle laufen, sonst handeln zwei Bots auf demselben Konto. Wo er läuft: gemeinsam/stand.md"
  dienst_anmelden
  sudo systemctl enable --quiet "$DIENST"
  if ! hochfahren; then
    protokoll
    sudo systemctl disable --quiet --now "$DIENST"
    stop "Der Bot läuft nicht sauber (Grund darüber). Der Dienst ist wieder aus."
  fi
  sag "Läuft"
  status
}

stoppen() {                             # der Bot wartet dabei bis zu 50 s auf eine laufende Order (BotEngine.herunterfahren)
  sudo systemctl disable --quiet --now "$DIENST" 2>/dev/null || true
  if laeuft; then stop "Der Dienst läuft noch"; fi
  sag "Der Übungs-Bot ist aus und bleibt es auch nach einem Neustart des Servers."
  waechter_gleich
}

status() {
  da
  echo "Dienst: $(systemctl is-active "$DIENST" || true), startet mit dem Server: $(systemctl is-enabled "$DIENST" 2>/dev/null || true)," \
       "läuft seit $(systemctl show -p ActiveEnterTimestamp --value "$DIENST"), Neustarts: $(systemctl show -p NRestarts --value "$DIENST")"
  echo "Fassung: $(als git -C "$ZIEL" log -1 --format='%h %cs %s')"
  bot_python server/uebung_status.py "${1:-8}" || true
  if [ -f "/etc/$PLAN.csv" ]; then plan_python zeigen || true; fi
  if [ -f "$WAECHTERSKRIPT" ]; then waechter_python zustand uebung || true; else echo "Wächter: aus. Einschalten: waechter"; fi
}

aktualisieren() {
  [ $# -ge 1 ] || stop "Aufruf: aktualisieren COMMIT"
  da
  local neu alt neue_pakete alte_pakete lief=nein
  neu=$(commit_holen "$@") || exit 1
  alt=$(als git -C "$ZIEL" rev-parse HEAD)
  alte_pakete=$(als readlink "$PAKETE/aktuell")
  if [ "$neu" = "$alt" ]; then sag "Diese Fassung liegt schon da (${neu:0:7})"; return; fi
  [ -z "$(als git -C "$ZIEL" status --porcelain)" ] || stop "In $ZIEL wurden Dateien von Hand geändert. Erst ansehen: git status"
  sag "Teste ${neu:0:7} neben dem laufenden Bot"
  neue_pakete=$(vorbereiten "$neu") || exit 1
  # Bis hier lief der alte Bot ungestört weiter. Ab jetzt wird nichts mehr aus dem Netz geholt, und eine abgerissene
  # Verbindung (SSH) hält das Skript nicht mehr an. Sonst bliebe der Bot aus.
  trap '' HUP INT TERM PIPE
  if laeuft; then lief=ja; still sudo systemctl stop "$DIENST" || stop "Der Dienst ließ sich nicht stoppen. Es bleibt bei ${alt:0:7}."; fi
  if still umschalten "$neu" "$neue_pakete"; then
    if [ $lief = nein ]; then sag "Umgeschaltet auf ${neu:0:7}. Der Bot war aus und bleibt aus."; return; fi
    if still hochfahren; then sag "Läuft mit ${neu:0:7}"; status || true; return; fi
    protokoll
  fi
  sag "Die neue Fassung läuft nicht sauber. Zurück zu ${alt:0:7}"
  still sudo systemctl stop "$DIENST" || true
  still umschalten "$alt" "$alte_pakete" || stop "Auch das Zurückschalten ging nicht (Grund darüber). Der Bot ist aus."
  if [ $lief = nein ]; then stop "Zurückgenommen. Der Bot war aus und bleibt aus."; fi
  still hochfahren || stop "Auch die alte Fassung läuft nicht. Liegt es am Netz oder an Trading 212? Der Dienst versucht es weiter."
  stop "Zurückgenommen. Es läuft wieder ${alt:0:7}."
}

entfernen() {
  sudo test -d "$ZIEL" || stop "Der Übungs-Bot ist nicht eingerichtet."
  if [ -f "/etc/$PLAN.csv" ]; then plan_weg; fi
  if [ -f "$WAECHTERSKRIPT" ]; then waechter_weg; fi
  stoppen
  sudo rm -f "/etc/systemd/system/$DIENST.service"     # nur die Kopie, das Original liegt im Ordner
  sudo systemctl daemon-reload
  local weg
  weg=$(in_den_korb uebungsbot)
  als git -C "$KLON" worktree move "$ZIEL" "$weg"
  sag "Verschoben nach $weg (samt Journal und Zugangsdaten)"
}

plan_python() { python3 -I -X utf8 "$PLANSKRIPT" "$@"; }

plan() {
  da
  [ ! -t 0 ] || stop "Der Plan kommt aus der Eingabe: plan < DATEI.csv"
  local neben inhalt zeiten
  neben=$(dirname "$SKRIPT")
  [ -f "$neben/uebung_plan.py" ] && [ -f "$neben/$PLAN.service" ] || stop "uebung_plan.py oder $PLAN.service fehlt neben diesem Skript. Nichts geändert."
  inhalt=$(tr -d '\r')
  # Geprüft wird mit der neuen Fassung, bevor sie gilt. Und nicht im Ordner daneben, denn da darf der Benutzer des Bots vielleicht nicht hineinsehen
  sudo install -m 755 -o root -g root "$neben/uebung_plan.py" "$PLANSKRIPT.neu"
  als python3 -I -X utf8 "$PLANSKRIPT.neu" pruefen <<<"$inhalt" || { sudo rm -f "$PLANSKRIPT.neu"; stop "Der Plan passt nicht (Grund darüber). Es bleibt, wie es war."; }
  sudo mv "$PLANSKRIPT.neu" "$PLANSKRIPT"
  zeiten=$(plan_python zeitgeber <<<"$inhalt")
  sudo install -m 644 "$neben/$PLAN.service" "/etc/systemd/system/$PLAN.service"
  sudo install -m 644 /dev/stdin "/etc/$PLAN.csv" <<<"$inhalt"
  sudo install -m 644 /dev/stdin "/etc/systemd/system/$PLAN.timer" <<<"$zeiten"
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet "$PLAN.timer"
  sudo systemctl restart "$PLAN.timer"
  sag "Der Fahrplan gilt. Der nächste Punkt ist dran am $(systemctl show -p NextElapseUSecRealtime --value "$PLAN.timer")"
  plan_python zeigen
}

plan_weg() {
  sudo systemctl disable --quiet --now "$PLAN.timer" 2>/dev/null || true
  sudo systemctl stop "$PLAN.service" 2>/dev/null || true      # läuft gerade „Netz weg“, darf der Bot damit wieder ins Internet
  als python3 -I -X utf8 "$PLANSKRIPT" abschied || true
  sudo rm -f "/etc/systemd/system/$PLAN.timer" "/etc/systemd/system/$PLAN.service" "/etc/$PLAN.csv" "$PLANSKRIPT"      # nur Kopien, die Originale liegen im Repo
  sudo systemctl daemon-reload
  sag "Der Fahrplan ist aus. Was er schon gemacht hat, steht noch in /var/lib/$PLAN/erledigt.csv"
}

waechter_python() { als python3 -I -B -X utf8 "$WAECHTERSKRIPT" "$@"; }
waechter_gleich() {                     # er sieht gleich nach, nicht erst in fünf Minuten. restart: Läuft gerade einer, hat er vielleicht noch den alten Stand gesehen
  if [ -f "$WAECHTERSKRIPT" ]; then sudo systemctl restart "$WAECHTER.service" 2>/dev/null || true; sag "$(waechter_python zustand uebung)"; fi
}

waechter() {
  da
  local neben
  neben=$(dirname "$SKRIPT")
  [ -f "$neben/waechter.py" ] && [ -f "$neben/$WAECHTER.service" ] && [ -f "$neben/$WAECHTER.timer" ] ||
    stop "waechter.py, $WAECHTER.service oder $WAECHTER.timer fehlt neben diesem Skript. Nichts geändert."
  sudo install -m 755 -o root -g root "$neben/waechter.py" "$WAECHTERSKRIPT"
  sudo install -m 644 -o root -g root "$neben/$WAECHTER.service" "$neben/$WAECHTER.timer" /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet --now "$WAECHTER.timer"
  sag "Der Wächter ist eingeschaltet und sieht ab jetzt alle fünf Minuten nach"
  waechter_gleich
}

waechter_weg() {
  if [ ! -f "$WAECHTERSKRIPT" ]; then sag "Der Wächter ist schon aus"; return; fi
  sudo systemctl disable --quiet --now "$WAECHTER.timer" 2>/dev/null || true
  sudo systemctl stop "$WAECHTER.service" 2>/dev/null || true               # sieht er gerade nach, stellte er den Alarm sonst gleich wieder
  if waechter_python absagen uebung; then sudo rm -rf "/var/lib/$WAECHTER"
  else                                  # sein Zettel bleibt: Nur darauf steht, unter welcher Kennung der Alarm bei ntfy liegt
    sag "ACHTUNG: Der Alarm ließ sich nicht absagen (Grund darüber). Kommt in den nächsten Stunden einer, ist er falsch. Verhindern: gleich noch einmal waechter und waechter_weg"
  fi
  sudo rm -f "/etc/systemd/system/$WAECHTER.service" "/etc/systemd/system/$WAECHTER.timer" "$WAECHTERSKRIPT"
  sudo systemctl daemon-reload
  sag "Der Wächter ist aus. Stirbt der Übungs-Bot, merkt es niemand"
}

# authorized_keys entscheidet, wer auf den Server kommt. Deshalb: neue Fassung daneben schreiben, mit einem zweiten Werkzeug nachzählen,
# dass kein anderer Schlüssel fehlt, die alte mit Datum aufheben, erst dann tauschen.
# LC_ALL=C und -a: Steht irgendwo in der Datei ein Zeichen, das kein Text ist, gibt grep sonst keine einzige Zeile aus.
nur_lesen()  { LC_ALL=C grep -aF "$LESEN" "$1" || true; }               # die Zeile des Lesezugangs
ohne_lesen() { LC_ALL=C grep -avF "$LESEN" "$1" || true; }              # alle anderen Zeilen
gueltige()   { { ssh-keygen -lf "$1" 2>/dev/null || true; } | awk '{print $2}' | sort; }     # Fingerabdrücke der Schlüssel, die SSH darin erkennt

schluessel_tauschen() {                 # $1 = neue Zeile für den Lesezugang oder nichts
  local datei=$HOME/.ssh/authorized_keys neu bleibt lesend
  neu=$(mktemp "$datei.XXXXXX")
  ohne_lesen "$datei" > "$neu"
  bleibt=$(gueltige "$neu")
  if [ -z "$bleibt" ]; then rm -f "$neu"; stop "In authorized_keys bliebe kein Schlüssel für die normale Anmeldung. Nichts geändert."; fi
  lesend=$(nur_lesen "$datei" | gueltige /dev/stdin)
  if [ "$(gueltige "$datei" | { grep -vxF -- "$lesend" || true; })" != "$bleibt" ]; then
    rm -f "$neu"; stop "authorized_keys ließ sich nicht sauber ändern. Nichts geändert."
  fi
  if [ -n "$1" ]; then echo "$1" >> "$neu"; fi
  cp -p "$datei" "$datei.vorher-$(date +%Y%m%d-%H%M%S)"
  mv "$neu" "$datei"
}

lesezugang() {
  [ ! -t 0 ] || stop "Der öffentliche Schlüssel kommt aus der Eingabe: lesezugang < DATEI.pub"
  local zeile quelle datei=$HOME/.ssh/authorized_keys
  quelle=$(dirname "$SKRIPT")/nur_lesen.sh
  [ -f "$quelle" ] || stop "nur_lesen.sh fehlt neben diesem Skript. Nichts geändert."
  zeile=$(tr -d '\r')
  [[ $zeile =~ ^ssh-ed25519\ [A-Za-z0-9+/=]{60,100}(\ [A-Za-z0-9@._-]+)?$ ]] ||
    stop "Das ist kein öffentlicher ed25519-Schlüssel (eine Zeile, beginnt mit ssh-ed25519). Nichts geändert."
  [ -s "$datei" ] || stop "authorized_keys fehlt. Nichts geändert."
  # Steht derselbe Schlüssel schon ohne Einschränkung da, gilt die erste Zeile, und er dürfte weiter alles.
  if [ "$(ohne_lesen "$datei" | { LC_ALL=C grep -acF -- "$(cut -d' ' -f2 <<<"$zeile")" || true; })" != 0 ]; then
    stop "Dieser Schlüssel darf auf dem Server schon mehr. Für den Lesezugang einen eigenen erzeugen. Nichts geändert."
  fi
  sudo install -m 755 -o root -g root "$quelle" "$LESEN"
  # restrict: kein Tunnel, kein Terminal, keine Weitergabe des Schlüssels. command: Egal, was der Aufrufer schickt, es läuft nur das.
  schluessel_tauschen "restrict,command=\"$LESEN\" $zeile"
  sag "Lesezugang eingetragen. Er kann nur: status, daten"
  sag "Diese Verbindung bitte offen lassen und in einem zweiten Fenster prüfen, dass die normale Anmeldung noch geht. Falls nicht: Die vorige Fassung liegt daneben, authorized_keys.vorher-DATUM."
}

lesezugang_weg() {
  schluessel_tauschen ""
  sudo rm -f "$LESEN"
  sag "Der Lesezugang ist ausgetragen."
}

befehl=${1:-hilfe}
shift || true
case "$befehl" in
  pruefen|einrichten|schluessel|einspielen|starten|status|stoppen|aktualisieren|entfernen|lesezugang|lesezugang_weg|plan|plan_weg|waechter|waechter_weg) "$befehl" "$@" ;;
  *) sed -n '2,/^set /p' "$SKRIPT" | sed '$d; s/^# \{0,1\}//' ;;
esac
