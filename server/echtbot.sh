#!/bin/bash
# Den echten Bot auf dem Server einrichten und bedienen. ECHTES GELD. Das Gegenstück für Spielgeld ist uebungsbot.sh.
#
# Läuft AUF dem Server, als Benutzer mit sudo (oli). Aufruf:   bash echtbot.sh BEFEHL      nach dem Einrichten:   sudo echtbot BEFEHL
# Der Umschalttag steht Schritt für Schritt in gemeinsam/wissen/betrieb.md.
#
#   pruefen                 Nur ansehen: Platz, Speicher, Uhr, vorhandene Dienste, Stand des Bots, und wie lange der Übungs-Bot schon so läuft.
#   einrichten COMMIT       Fassung holen und testen, Benutzer, Ordner und Dienst anlegen. Startet nichts.
#   schluessel < DATEI      Zugangsdaten des echten Kontos eintragen. Sie kommen aus der Eingabe und erscheinen nirgends.
#   starten                 Stufe 1: Dienst einschalten. Der Bot sieht Konto, Depot und Ziel, handelt aber nicht.
#   status                  Wie geht es ihm?
#   meine_stuecke           Was liegt im Depot, und wem gehört es? Mit ALLES-DAVON-GEHOERT-MIR dahinter: Was nicht vom Bot ist, gehört ab jetzt
#                           einem Menschen. Das verkauft der Bot nie.
#   scharf EINSATZ DILARA-HAT-JA-GESAGT
#                           Stufe 2: Er handelt mit echtem Geld, höchstens mit EINSATZ Prozent des Kontos. Auch, um den Einsatz zu ändern.
#                           Nach jedem „starten“ fragt es einmal nach dem Bot auf dem Mac.
#   entschaerfen            Zurück auf Stufe 1. Verkauft nichts.
#   stoppen                 Dienst ausschalten. Offene Positionen bleiben, wie sie sind.
#   alles_verkaufen         NOTFALL: verkauft sofort alles, was dem Bot gehört, und lässt ihn danach aus. Geht auch, wenn er gerade hängt.
#                           Noch einmal aufrufen schadet nie: Der zweite wartet auf den ersten und sieht dann nach.
#   grenze ZAHL DILARA-HAT-JA-GESAGT
#                           Der höchste erlaubte Einsatz in Prozent. In der ersten Woche 10, danach höchstens 50.
#   aktualisieren COMMIT    Neue Fassung erst daneben testen, dann umschalten. Läuft sie nicht, zurück zur alten. Die Stufe bleibt, wie sie ist.
#   entfernen               Dienst abmelden, Schlüssel löschen, Ordner in den Papierkorb schieben. Löscht keine Daten. Gehört dem Bot noch etwas,
#                           erst nach alles_verkaufen, oder mit STUECKE-BLEIBEN-LIEGEN dahinter.
#
# Ab „starten“ passt der Wächter auf (waechter.py): Gibt der Bot kein Lebenszeichen mehr, kommt ein Alarm aufs Handy. „stoppen“ sagt ihn ab.
# COMMIT muss in main stehen, und derselbe Handelscode muss vorher an 7 Tagen beim Übungs-Bot gelaufen sein.
# Die anderen Bots (tradebot, tradebot-sim, tradebot-uebung) fasst dieses Skript nicht an. Nachsehen ohne Rechte: nur_lesen.sh.
set -Eeuo pipefail
trap 'echo "ABBRUCH in Zeile $LINENO" >&2' ERR
# Vieles hier steht so ähnlich in uebungsbot.sh. Das ist Absicht: Dort gehört alles dem Benutzer des Bots, hier fast alles root. Ein gemeinsamer
# Teil müsste beides können, und ein Fehler darin träfe den Übungs-Bot, der gerade läuft.
SKRIPT=$(readlink -f "${BASH_SOURCE[0]}")
# Code, Einstellungen und Schlüssel gehören root. So kann sich der Bot nicht selbst scharf schalten, auch nicht über sein Dashboard. Deshalb
# läuft das Skript als root, und was Code aus dem Repo ausführt, läuft als Benutzer des Bots (siehe als).
if [ "$(id -u)" != 0 ]; then exec sudo bash "$SKRIPT" "$@"; fi
umask 027                               # neue Dateien: root darf alles, der Bot darf lesen, sonst darf niemand etwas
cd /

GITHUB=https://github.com/oliveringeln-cell/trading212-bot.git
BASIS=/opt/tradebot-echt
KLON=$BASIS/klon                        # nur zum Holen neuer Fassungen
ZIEL=$BASIS/bot                         # der Bot. Schreiben darf er nur in data/
PAKETE=$BASIS/pakete                    # Python-Umgebungen. „aktuell“ zeigt auf die benutzte
PRUEFORDNER=$BASIS/pruefung             # nur kurz da, während eine neue Fassung getestet wird
KORB=$BASIS/papierkorb
ETC=/etc/tradebot-echt
SCHLUESSEL=$ETC/schluessel.env          # Zugangsdaten des echten Kontos. Darf nur root lesen
DASHBOARD=$ETC/dashboard.env            # Name und Passwort des Dashboards. Darf nur root lesen
GRENZE=$ETC/grenze                      # höchster erlaubter Einsatz in Prozent
UMBAU=$ETC/umbau                        # liegt nur da, während „aktualisieren“ den Ordner umstellt. Darin steht, wohin es zurückginge: COMMIT UMGEBUNG
EINSTELLUNGEN=$ZIEL/settings.local.json
DIENST=tradebot-echt
WAECHTER=$DIENST-waechter               # Dienst und Zeitgeber des Wächters
BENUTZER=tradebot-echt
PORT=8011
NOTVERKAUF=/run/$DIENST.notverkauf      # gesperrt, solange ein Notverkauf läuft
HALT=/run/$DIENST.halt                  # entsteht bei jedem Entschärfen, Anhalten und Notverkauf (siehe gilt_noch)
KURZ=/usr/local/sbin/echtbot            # Verweis auf dieses Skript, damit „sudo echtbot BEFEHL“ genügt
UEBUNG=/opt/tradebot/uebungsbot         # der Übungs-Bot: Hier läuft jede Fassung zuerst
UEBUNG_PAKETE=/opt/tradebot/uebungsbot-pakete
UEBUNG_DIENST=tradebot-uebung
UEBUNG_BENUTZER=tradebot
ALT=/opt/tradebot/trading212-bot        # der erste Bot auf dem Server. Er läuft ohne Zugang zu einem Konto, und so muss es bleiben
HANDELSCODE=(app run.py requirements.txt settings.json watchlist.json)      # Ändert sich davon nichts, handelt eine Fassung genau wie die andere
TAGE=7                                  # an so vielen Tagen muss er beim Übungs-Bot gelaufen sein
WARTEN=180                              # so viele Sekunden darf der erste Durchlauf nach einem Start brauchen
TESTS="test_engine_paths test_swing test_haertung test_kalender test_etf_modus test_etf_befunde test_not_aus test_echtbot"
JA=DILARA-HAT-JA-GESAGT
MAC=MAC-SCHLUESSEL-GELOESCHT
MEINE=ALLES-DAVON-GEHOERT-MIR
LIEGT=STUECKE-BLEIBEN-LIEGEN
OHNE_EINSTELLUNGEN="ALARM: Die Einstellungen fehlen ($EINSTELLUNGEN). Hat sie jemand gelöscht: entschaerfen legt sie neu an, dann gilt Stufe 1. Wurde das Einrichten unterbrochen: entfernen, dann einrichten COMMIT"
APP="Jetzt hilft nur noch die App von Trading 212: erst den Schlüssel „Server“ löschen, dann dort verkaufen (gemeinsam/wissen/notfall.md)."
if [ "${GITHUB_ACTIONS:-}" = true ]; then WARTEN=${PROBE_WARTEN:-$WARTEN}; TESTS=${PROBE_TESTS:-$TESTS}; fi      # nur für probe_echt.sh

sag()  { echo "$(date +%H:%M:%S) $*" >&2 || true; }
stop() { trap - ERR; echo "ABBRUCH: $*" >&2 || true; exit 1; }
als() {                                 # als Benutzer des Bots. Nicht mit sudo: Das stirbt mit einer abgerissenen Verbindung (SSH) und nimmt den
  setpriv --reuid="$BENUTZER" --regid="$BENUTZER" --init-groups --no-new-privs \
    env HOME="$BASIS" USER="$BENUTZER" LOGNAME="$BENUTZER" "$@"             # Befehl mit, im schlimmsten Fall mitten im Notverkauf
}
helfer() {                              # $1 = Programm aus server/. Geheimes bekommt es über die Eingabe, nie als Argument (Prozessliste)
  local programm=$1; shift              # spätestens nach 15 Minuten ist Schluss: Im Notfall soll niemand auf ein hängendes Programm warten
  als timeout --signal=KILL 900 env -C "$ZIEL" PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME="/var/cache/$DIENST" \
    "$PAKETE/aktuell/bin/python" "server/$programm" "$@"
}
da() {                                  # $1 = ohne: Die Einstellungen dürfen fehlen, weil der Befehl sie neu anlegt oder gerade das zeigen soll
  [ -d "$ZIEL" ] || stop "Der echte Bot ist nicht eingerichtet. Erst: einrichten COMMIT"
  [ -f "$EINSTELLUNGEN" ] || [ "${1:-}" = ohne ] || stop "$OHNE_EINSTELLUNGEN"
}
still() {                               # führt einen Befehl aus und zeigt seine Ausgabe erst danach, und nur bei einem Fehler. Ohne das
  local aus                             # schreibt git in eine abgerissene Verbindung und stirbt daran, mitten im Umschalten
  if aus=$("$@" 2>&1); then return 0; fi
  if [ -n "$aus" ]; then sag "$aus"; fi
  return 1
}
zeig() {                                # dasselbe für Befehle, deren Ausgabe immer wichtig ist
  local aus ergebnis=0
  aus=$("$@" 2>&1) || ergebnis=$?
  echo "$aus" || true
  return $ergebnis
}
laeuft() {                              # auch „wartet gerade auf den nächsten Startversuch“ zählt als laufend
  case "$(systemctl show -p ActiveState --value "$DIENST")" in active|activating|reloading|deactivating) return 0 ;; esac
  return 1
}
allein() {                              # nie zwei Befehle zugleich, die etwas ändern. Anhalten und verkaufen gehen trotzdem immer
  exec 9>"/run/$DIENST.schloss"
  flock -n 9 || stop "Gerade läuft schon ein anderer Befehl von echtbot.sh. Bitte warten, bis er fertig ist."
  if verkauft_gerade; then stop "Gerade läuft ein Notverkauf. Bitte warten, bis er fertig ist (zu sehen im status)."; fi
}
verkauft_gerade() { ! flock -n -s "$NOTVERKAUF" true; }                     # vielleicht noch aus einer abgerissenen Verbindung
unaufhaltsam() { trap '' HUP INT QUIT TERM TSTP PIPE; }                     # ab hier hält weder eine abgerissene Verbindung (SSH) noch Strg+C das Skript an

vergessen() { systemctl reset-failed "$DIENST" 2>/dev/null || true; }       # Ließ er sich nur gewaltsam beenden, stünde im status sonst „failed“
belegt() { [ -n "$(ss -Hltn "sport = :$PORT")" ]; }                         # lauscht auf dem Port schon jemand?
antwortet_der_bot() {                   # Lauscht auf dem Port wirklich der Bot? Sonst bekäme ein fremdes Programm sein Passwort
  local pid
  pid=$(systemctl show -p MainPID --value "$DIENST")
  [ "$pid" != 0 ] && [[ $(ss -Hltnp "sport = :$PORT") == *"pid=$pid,"* ]]
}
frage_bot()   { antwortet_der_bot && helfer echt_status.py "$@" < "$DASHBOARD"; }           # das laufende Programm
frage_konto() { helfer echt_konto.py "$@" < "$SCHLUESSEL"; }                                # Trading 212 selbst, ohne den Bot

einstellungen() {                       # $1 = handeln (true oder false), $2 = Einsatz in Prozent. Nur hier wird settings.local.json geschrieben
  local neu=$EINSTELLUNGEN.$$.tmp       # mit eigener Nummer, falls es in zwei Fenstern zugleich geschieht
  printf '{"strategy_mode": "etf", "etf_taktik": "h1_bremse", "etf_einsatz_pct": %s, "etf_echtgeld": %s, "equity_kill_pct": 10, "auto_start": true, "tagesbericht_enabled": true}\n' \
    "$2" "$1" > "$neu" && chown "root:$BENUTZER" "$neu" && chmod 640 "$neu" && mv "$neu" "$EINSTELLUNGEN" || { rm -f "$neu"; return 1; }
}
ist_scharf() { grep -q '"etf_echtgeld": true' "$EINSTELLUNGEN"; }
einsatz()    { sed -n 's/.*"etf_einsatz_pct": \([0-9]*\).*/\1/p' "$EINSTELLUNGEN"; }
was_gilt()   { if ist_scharf; then echo "scharf mit höchstens $(einsatz) %"; else echo "Stufe 1, er handelt nicht"; fi; }
entwaffnen() {                          # Stufe 1. Der Einsatz ist dann nur zur Ansicht
  local zahl
  touch "$HALT" || true                 # zuerst die Marke, dann die Einstellung. „scharf“ macht es umgekehrt, so geht kein Entschärfen verloren
  zahl=$(cat "$GRENZE" 2>/dev/null || true)
  [[ $zahl =~ ^[1-9][0-9]?$ ]] || zahl=10                       # leer oder weg (Platte voll, Stromausfall): Ohne Zahl schriebe das Skript selbst kaputte Einstellungen
  einstellungen false "$zahl"
}
# Läuft hier „scharf“, und jemand entschärft inzwischen in einem anderen Fenster oder hält an? Das geht immer vor
gilt_noch()  { [ ! -e "$HALT" ]; }

# Die nächsten fünf geben ein Ergebnis aus und werden deshalb als x=$(...) aufgerufen. Dort bricht bash bei Fehlern nicht von
# selbst ab, darum steht hinter jedem Schritt, was bei einem Fehler passiert.
uebung_git() { sudo -H -u "$UEBUNG_BENUTZER" git -C "$UEBUNG" "$@"; }

tage_beim_uebungsbot() {                # $1 = Handelscode, so wie git rev-parse ihn nennt. An wie vielen Tagen hat der Übungs-Bot genau damit gearbeitet?
  # Welche Fassung dort wann lag, weiß git. Ob der Bot dabei auch lief, weiß das Protokoll seines Dienstes: Es zählen nur Tage, an denen Trading 212
  # ihm sein Depot gezeigt hat. Zwei Fassungen mit gleichem HANDELSCODE zählen zusammen, eine Änderung an der Doku kostet also keine neue Woche.
  local commit seit bis=now
  while read -r commit seit; do         # die neueste zuerst
    seit=${seit//[!0-9]/}
    if [ "$(uebung_git rev-parse "${HANDELSCODE[@]/#/$commit:}" 2>/dev/null || true)" = "$1" ]; then
      journalctl -u "$UEBUNG_DIENST" --since "@$seit" --until "$bis" -q --no-pager -o short-iso -g 'equity/(portfolio|positions) "HTTP/1.1 200' | cut -c1-10 || true
    fi
    bis=@$seit
  done < <(uebung_git reflog show --date=unix --format='%H %gd' HEAD) | sort -u | wc -l
}

commit_holen() {                        # $1 = Commit. Gibt seinen vollen Namen aus
  local voll code tage
  # „main“ meinte hier den Stand von damals, als dieser Klon entstand, und das wäre ein stiller Rückschritt. Das ^ heißt: die Fassung davor
  [[ $1 =~ ^[0-9a-f]{7,40}\^?$ ]] || stop "COMMIT ist die Nummer einer Fassung, zum Beispiel 61d7541. „$1“ ist keine"
  if [ ! -d "$KLON" ]; then             # erst daneben: Ein halber Klon (Verbindung oder Strom weg) stünde sonst für immer im Weg
    rm -rf "$KLON.neu"
    git clone --quiet --no-checkout "$GITHUB" "$KLON.neu" >&2 && mv "$KLON.neu" "$KLON" || stop "GitHub nicht erreichbar"
  fi
  [ "$(git -C "$KLON" config --get remote.origin.url)" = "$GITHUB" ] || stop "$KLON holt seinen Code nicht von $GITHUB"
  git -C "$KLON" fetch --quiet --prune origin || stop "GitHub nicht erreichbar"
  voll=$(git -C "$KLON" rev-parse --verify --quiet "$1^{commit}") || stop "Commit $1 gibt es nicht"
  git -C "$KLON" merge-base --is-ancestor "$voll" origin/main || stop "Commit $1 steht nicht in main. Echtes Geld bekommt nur, was geprüft und gemergt ist"
  git -C "$KLON" cat-file -e "$voll:server/$DIENST.service" 2>/dev/null || stop "Commit $1 ist älter als dieses Skript"
  [ -d "$UEBUNG" ] || stop "Der Übungs-Bot ist nicht eingerichtet. Ohne ihn hat diese Fassung niemand geprobt"
  code=$(git -C "$KLON" rev-parse "${HANDELSCODE[@]/#/$voll:}") || stop "In Commit $1 fehlt etwas vom Handelscode"
  [ -z "$(uebung_git status --porcelain --untracked-files=no -- "${HANDELSCODE[@]}")" ] || stop "Beim Übungs-Bot wurde der Handelscode von Hand geändert. Dann sagen seine Tage nichts"
  tage=$(tage_beim_uebungsbot "$code") || exit 1
  [ "$tage" -ge "$TAGE" ] || stop "Mit diesem Handelscode lief der Übungs-Bot erst an $tage Tagen, nötig sind $TAGE. Erst dort: aktualisieren $1, dann abwarten"
  sag "Dieser Handelscode lief beim Übungs-Bot an $tage Tagen"
  echo "$voll"
}

umgebung() {                            # $1 = Ordner mit requirements.txt. Gibt die passende Python-Umgebung aus, legt sie beim ersten Mal an
  # Es gelten genau die Versionen, mit denen der Übungs-Bot läuft. requirements.txt grenzt manche nur ein, und ein neueres yfinance hätte
  # dort niemand geprobt.
  local name liste ort
  name=$(sha256sum "$1/requirements.txt" | cut -c1-12) || stop "requirements.txt fehlt"
  liste=$(sudo -H -u "$UEBUNG_BENUTZER" "$UEBUNG_PAKETE/$name/bin/python" -m pip freeze --disable-pip-version-check | grep -xE '[A-Za-z0-9._-]+==[A-Za-z0-9._+!-]+') ||
    stop "Der Übungs-Bot hat keine Python-Umgebung zu dieser requirements.txt. Am echten Bot wurde nichts geändert"
  ort=$PAKETE/$name-$(sha256sum <<<"$liste" | cut -c1-12)
  if [ ! -f "$ort/fertig" ]; then
    sag "Python-Pakete holen (Umgebung ${ort##*/})"
    # Anlegen muss sie der Bot, denn beim Installieren läuft fremder Code. Danach gehört sie root.
    { rm -rf "$ort" && install -d -m 2750 -o root -g "$BENUTZER" "$PAKETE" && echo "$liste" > "$ort.txt" && install -d -m 2750 -o "$BENUTZER" -g "$BENUTZER" "$ort" &&
      als python3.12 -m venv --clear "$ort" &&
      als "$ort/bin/python" -m pip install --quiet --disable-pip-version-check --no-cache-dir -r "$1/requirements.txt" -c "$ort.txt" >&2 &&
      chown -hR "root:$BENUTZER" "$ort" && chmod -R g-w,o= "$ort" && touch "$ort/fertig"; } ||
      { rm -rf "$ort"; stop "Die Python-Pakete ließen sich nicht holen. Am echten Bot wurde nichts geändert."; }
  fi
  echo "$ort"
}

vorbereiten() {                         # $1 = voller Commit. Holt seine Pakete, testet ihn in einem eigenen Ordner, gibt seine Python-Umgebung aus
  local ort t aus weg=$PRUEFORDNER/wegwerf
  pruefordner_weg || stop "$PRUEFORDNER lässt sich nicht wegräumen"
  git -C "$KLON" worktree add --quiet --detach "$PRUEFORDNER" "$1" >&2 || stop "$PRUEFORDNER lässt sich nicht anlegen"
  ort=$(umgebung "$PRUEFORDNER") || exit 1
  install -d -m 700 -o "$BENUTZER" -g "$BENUTZER" "$weg" "$PRUEFORDNER/data" || stop "$weg lässt sich nicht anlegen"
  aus=$(mktemp)
  for t in $TESTS; do                   # die Tests benutzen Wegwerf-Ordner, nie data/ des Bots, und kein Konto. Sie verschwinden mit dem Prüfordner
    if als env -C "$PRUEFORDNER" HOME="$weg" TMPDIR="$weg" PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 "$ort/bin/python" -W ignore "tests/$t.py" >"$aus" 2>&1; then
      sag "Test $t grün"
    else
      tail -25 "$aus" >&2; rm -f "$aus"; stop "Test $t ist rot. Am echten Bot wurde nichts geändert."
    fi
  done
  rm -f "$aus"
  pruefordner_weg || stop "$PRUEFORDNER lässt sich nicht wegräumen"
  echo "$ort"
}

pruefordner_weg() {
  if [ -e "$PRUEFORDNER" ]; then git -C "$KLON" worktree remove --force "$PRUEFORDNER" >&2; fi
}

dienst_anmelden() {                     # die Dienst-Datei kommt immer aus der Fassung, die gerade im Ordner liegt
  install -m 644 "$ZIEL/server/$DIENST.service" "/etc/systemd/system/$DIENST.service" && systemctl daemon-reload
}

umbau_beginnt() {                       # $1 = Commit, $2 = Python-Umgebung, zu denen es zurückginge
  echo "$1 $2" > "$UMBAU.tmp" && sync "$UMBAU.tmp" && mv "$UMBAU.tmp" "$UMBAU" && sync "$ETC" || { rm -f "$UMBAU.tmp"; return 1; }
}
umschalten() {                          # $1 = Commit, $2 = seine Python-Umgebung. Der Dienst muss stehen. Braucht kein Netz
  # Fällt hier der Strom aus, liegt alter Code neben neuem. Dann bleibt $UMBAU liegen, der Bot startet nicht (pruefe_echt.py), und das nächste
  # „aktualisieren“ baut den Ordner neu auf. Darum --force, und darum muss ein Schloss weg, das git dabei liegen ließ
  rm -f "$(git -C "$ZIEL" rev-parse --absolute-git-dir)/index.lock" &&
    git -C "$ZIEL" checkout --quiet --force --detach "$1" && ln -sfn "$2" "$PAKETE/aktuell" && dienst_anmelden && sync && rm -f "$UMBAU"
}

wacht() {                               # eine Zeile vom Wächter: Bis wann ist der Alarm gestellt?
  als python3.12 -I -B -X utf8 "$ZIEL/server/waechter.py" zustand echt 2>/dev/null || echo "Wächter: KEIN ALARM GESTELLT, er läuft nicht"
}
waechter() {                            # Der Wächter sieht gleich nach, nicht erst in fünf Minuten. „an“: meldet ihn vorher an. Hält nie etwas auf
  if [ "${1:-}" = an ]; then            # auch seine Dateien kommen immer aus der Fassung, die gerade im Ordner liegt
    install -m 644 "$ZIEL/server/$WAECHTER.service" "$ZIEL/server/$WAECHTER.timer" /etc/systemd/system/ && systemctl daemon-reload &&
      systemctl enable --quiet --now "$WAECHTER.timer" || sag "ACHTUNG: Der Wächter ließ sich nicht einschalten. Der Bot läuft, aber wenn er stirbt, merkt es niemand"
  fi
  if [ -f "/etc/systemd/system/$WAECHTER.timer" ]; then
    systemctl restart "$WAECHTER.service" 2>/dev/null || true               # restart: Läuft gerade einer, hat er vielleicht noch den alten Stand gesehen
    sag "$(wacht)"
  fi
}

hochfahren() {                          # startet und wartet auf einen Durchlauf ohne Fehler. $1 = start: drückt dabei einmal den Knopf „Start“
  local ende knopf=${1:-}
  vergessen
  systemctl is-enabled --quiet "$DIENST" || { echo "Der Dienst ist ausgeschaltet (in einem zweiten Fenster?). Dann bleibt er aus"; return 1; }
  systemctl start "$DIENST" || return 1
  ende=$((SECONDS + WARTEN))
  while (( SECONDS < ende )); do
    if [ "$knopf" = start ]; then
      if frage_bot start >/dev/null 2>&1; then knopf=; fi
    elif frage_bot gesund >/dev/null 2>&1; then waechter an; return 0; fi
    sleep 5
  done
  return 1
}

in_den_korb() {                         # $1 = Name. Gibt einen Platz im Papierkorb aus, den es noch nicht gibt
  local platz nr=1
  install -d -m 700 "$KORB"
  platz="$KORB/$1-$(date +%Y%m%d-%H%M%S)"
  while [ -e "$platz" ]; do nr=$((nr + 1)); platz="${platz%_*}_$nr"; done
  echo "$platz"
}

lesbar() { als python3.12 -X utf8 "$ZIEL/server/echt_status.py" filtern; }  # nimmt Beträge und Stückzahlen heraus: Diese Ausgabe landet in Chats
protokoll() { journalctl -u "$DIENST" -n "${1:-25}" --no-pager -q -o cat | lesbar >&2 || true; }
gehoert_ihm() {                         # Um die Stücke des Bots kümmert sich gleich niemand mehr: sagen, welche das sind
  local titel
  titel=$(helfer echt_status.py gehoert) || titel="unbekannt, das Journal ist nicht lesbar"
  if [ -n "$titel" ]; then sag "ACHTUNG: Dem Bot gehört noch etwas in $titel. Das liegt jetzt da, und niemand verkauft es. Verkaufen: alles_verkaufen, oder in der App"; fi
}

pruefen() {
  echo "System:   $(. /etc/os-release; echo "$PRETTY_NAME"), $(nproc) Kerne, $(python3.12 --version), systemd $(systemctl --version | awk 'NR==1{print $2}')"
  echo "Speicher: $(free -h | awk 'NR==2{print $7 " von " $2 " frei"}'), Platte: $(df -h /opt | awk 'NR==2{print $4 " von " $2 " frei"}')"
  echo "Uhr:      $(date), abgeglichen: $(timedatectl show -p NTPSynchronized --value)"
  echo "Dienste:"
  systemctl list-units --all --plain --no-legend 'tradebot*' | sed 's/^/  /'
  if [ -d "$UEBUNG" ]; then
    echo "Übungs-Bot: $(uebung_git log -1 --format='%h %cs %s')"
    local code tage=
    if code=$(uebung_git rev-parse "${HANDELSCODE[@]/#/HEAD:}"); then tage=$(tage_beim_uebungsbot "$code") || true; fi
    echo "            Mit diesem Handelscode lief er bisher an ${tage:-?} Tagen (für das echte Konto nötig: $TAGE)"
  else echo "Übungs-Bot: nicht eingerichtet"; fi
  echo "Port $PORT: $(belegt && echo belegt || echo frei)"
  if [ -d "$ZIEL" ]; then status || true; else echo "Echter Bot: nicht eingerichtet"; fi
  if [ -f "$SCHLUESSEL" ] && [ -f "$ETC/gestartet" ]; then frage_konto andere "$(cat "$ETC/gestartet")" || true; fi       # nicht im status: Der soll auch bei einem Ausfall schnell sein
}

ohne_zusatzrechte() {                   # Manche Rechner geben allem Neuen unter /opt eigene Rechte mit (ACL). Bei GitHub heißen sie: Jeder darf schreiben.
  python3.12 - "$@" <<'EOF'             # Das umask oben gälte dann nicht. Muss laufen, bevor in den Ordnern etwas entsteht
import os, sys
for ordner in sys.argv[1:]:
    for name in {"system.posix_acl_access", "system.posix_acl_default"} & set(os.listxattr(ordner)):
        os.removexattr(ordner, name)
EOF
}

einrichten() {
  [ $# = 1 ] || stop "Aufruf: einrichten COMMIT"
  if [ -e "$ZIEL" ]; then stop "$ZIEL gibt es schon. Neue Fassung: aktualisieren COMMIT. Neu anfangen: entfernen"; fi
  local voll pakete
  getent passwd "$BENUTZER" >/dev/null || useradd --system --user-group --home-dir "$BASIS" --no-create-home --shell /usr/sbin/nologin "$BENUTZER"
  install -d -m 2750 -o root -g "$BENUTZER" "$BASIS" "$ETC"      # die 2: Neues darin gehört wieder zur Gruppe des Bots
  ohne_zusatzrechte "$BASIS" "$ETC"
  voll=$(commit_holen "$1") || exit 1
  sag "Teste Fassung ${voll:0:7}"
  pakete=$(vorbereiten "$voll") || exit 1
  echo 10 > "$GRENZE"
  rm -f "$ETC"/{gestartet,bestaetigt,erstmals-scharf,umbau}        # Reste eines „entfernen“, bei dem der Strom ausfiel. Mit ihnen fragte „scharf“ nicht nach dem Mac
  install -m 600 -o root -g root /dev/stdin "$DASHBOARD" <<<"DASHBOARD_USERNAME=echtbot
DASHBOARD_PASSWORD=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  git -C "$KLON" worktree add --quiet --detach "$ZIEL" "$voll"
  install -d -m 700 -o "$BENUTZER" -g "$BENUTZER" "$ZIEL/data"
  ln -sfn "$pakete" "$PAKETE/aktuell"
  dienst_anmelden
  ln -sfn "$ZIEL/server/echtbot.sh" "$KURZ"
  sync                                  # was bis hier entstand, soll auch einen Stromausfall gleich danach überstehen
  entwaffnen                            # zuletzt: Daran erkennt das Skript, dass alles da ist (siehe da)
  sag "Eingerichtet in $ZIEL. Es läuft noch nichts. Weiter mit: schluessel, dann starten. Ab jetzt genügt „sudo echtbot BEFEHL“"
}

schluessel() {
  da
  if laeuft; then stop "Der Bot läuft. Erst: stoppen"; fi
  [ ! -t 0 ] || stop "Die Zugangsdaten kommen aus der Eingabe: schluessel < DATEI"
  local angaben name wert datei
  angaben=$(helfer pruefe_echt.py angaben) || stop "Mit der Datei stimmt etwas nicht (Grund darüber). Nichts eingetragen."
  for name in T212_API_KEY T212_API_SECRET; do                              # ein Schlüssel für zwei Bots: Dann handeln beide auf demselben Konto
    wert=$(sed -n "s/^$name=//p" <<<"$angaben")
    for datei in "$UEBUNG/.env" "$ALT/.env"; do
      if [ -f "$datei" ] && grep -qF -f <(printf '%s\n' "$wert") "$datei"; then
        stop "$name steht auch in $datei. Jeder Bot braucht seinen eigenen Schlüssel. Nichts eingetragen."
      fi
    done
  done
  helfer echt_konto.py schluessel <<<"$angaben" || stop "Damit kommt der Bot nicht an das echte Konto (Grund darüber). Nichts eingetragen."
  # Der alte wird überschrieben, eine Kopie wäre nur ein Risiko. Fällt zwischen den beiden Befehlen der Strom aus, bleibt eine: entfernen löscht auch sie
  install -m 600 -o root -g root /dev/stdin "$SCHLUESSEL.neu" <<<"$angaben"
  mv "$SCHLUESSEL.neu" "$SCHLUESSEL"
  if sudo -u "$UEBUNG_BENUTZER" cat "$SCHLUESSEL" >/dev/null 2>&1; then
    rm -f "$SCHLUESSEL"; stop "Der Benutzer $UEBUNG_BENUTZER konnte den Schlüssel lesen. Er ist wieder gelöscht. Bitte die Rechte von $ETC ansehen."
  fi
  sag "Eingetragen. Gilt ab dem nächsten Start. Die Datei, aus der die Angaben kamen, jetzt bitte löschen"
  push_da
}

push_da() {                             # ohne Meldungen aufs Handy merkt niemand, wenn der Bot steht oder der Not-Aus auslöst
  grep -q '^PUSH_URL=' "$SCHLUESSEL" ||
    sag "WARNUNG: PUSH_URL fehlt. Es kommen KEINE Meldungen aufs Handy, auch nicht im Notfall. Eintragen: Zeile PUSH_URL=https://… in die Datei, dann noch einmal schluessel (siehe .env.example)"
}

starten() {
  da ohne
  [ -f "$SCHLUESSEL" ] || stop "Zugangsdaten fehlen. Erst: schluessel < DATEI"
  if laeuft; then stop "Der Dienst läuft schon oder versucht es gerade. Ansehen: status. Neu anfangen: erst stoppen"; fi
  if belegt; then stop "Port $PORT ist belegt, dort läuft ein anderes Programm: $(ss -Hltnp "sport = :$PORT" | grep -o 'users:.*' || true). Nichts gestartet."; fi
  if [ -f "$ALT/.env" ] && grep -qiE "^[[:space:]]*(export[[:space:]]+)?T212_ENVIRONMENT[[:space:]]*=[[:space:]]*[\"']?live" "$ALT/.env"; then
    stop "In $ALT/.env steht auch ein Zugang zum echten Konto. Nie zwei Bots auf einem Konto. Nichts gestartet."
  fi
  push_da
  entwaffnen
  dienst_anmelden
  date +%s > "$ETC/gestartet"           # ab hier darf kein anderes Programm mehr handeln (siehe echt_konto.py bereit)
  rm -f "$ETC/bestaetigt"               # solange er aus war, kann auf dem Mac wieder einer laufen: „scharf“ fragt neu danach
  systemctl enable --quiet "$DIENST"
  if ! hochfahren start; then
    protokoll
    systemctl disable --quiet --now "$DIENST"
    stop "Der Bot läuft nicht sauber (Grund darüber). Der Dienst ist wieder aus. Liegen ungeklärte Stücke im Depot? Ansehen: meine_stuecke"
  fi
  sag "Läuft in Stufe 1: Er sieht zu und handelt nicht"
  status || true
  echo "
Vor „scharf“ bitte selbst nachsehen:
  1. Ist der Bot auf dem Mac aus und sein Schlüssel in der App gelöscht?
  2. Kam aufs Handy die Meldung „ETF-Modus: kein Handel mit echtem Geld“?
  3. Passt das Depot oben zur App, und ist alles Geld schon auf dem Konto? (Später abheben zählt beim Not-Aus wie ein Verlust.)"
}

meine_stuecke() {
  da
  [ -f "$SCHLUESSEL" ] || stop "Zugangsdaten fehlen. Erst: schluessel < DATEI"
  local ergebnis=0
  case "${1:-}" in
    "")       frage_konto stuecke || ergebnis=$? ;;
    "$MEINE") frage_konto stuecke eintragen || ergebnis=$? ;;
    *)        stop "Aufruf: meine_stuecke (nur ansehen) oder meine_stuecke $MEINE. Nichts geändert." ;;
  esac
  if [ $ergebnis = 3 ]; then
    sag "Gehört das UNGEKLÄRTE dir oder einem anderen Menschen? Dann: meine_stuecke $MEINE. Sonst in der App verkaufen"
  elif [ $ergebnis != 0 ]; then stop "Nichts eingetragen (Grund darüber)."
  elif [ $# = 1 ]; then sag "Eingetragen. Was einem Menschen gehört, verkauft der Bot nie, auch nicht im Notfall"; fi
}

scharf() {
  da
  rm -f "$HALT"                         # ab jetzt zählt, was in einem anderen Fenster passiert (siehe gilt_noch)
  [[ ${1:-} =~ ^[1-9][0-9]?$ ]] || stop "Aufruf: scharf EINSATZ $JA. EINSATZ ist eine ganze Zahl in Prozent, zum Beispiel 10. Nichts geändert."
  local grenze start bestaetigt=0 ergebnis=0
  grenze=$(cat "$GRENZE")
  [ "$1" -le "$grenze" ] || stop "Vereinbart sind höchstens $grenze %, verlangt sind $1 %. Nichts geändert. (Neue Vereinbarung: grenze ZAHL $JA)"
  [ "${2:-}" = "$JA" ] || stop "Das schaltet den Handel mit echtem Geld ein. Hat Dilara zugestimmt? Dann: scharf $1 $JA. Nichts geändert."
  laeuft || stop "Der Bot läuft nicht. Erst: starten, und ansehen, was er zeigt. Nichts geändert."
  frage_bot gesund || stop "Der Bot meldet einen Fehler oder antwortet nicht. Ansehen: status. Nichts geändert."
  start=$(cat "$ETC/gestartet")
  if [ -f "$ETC/bestaetigt" ]; then bestaetigt=$(cat "$ETC/bestaetigt"); fi
  frage_konto bereit "$start" "$bestaetigt" || ergebnis=$?
  if [ $ergebnis = 3 ]; then
    [ "${3:-}" = "$MAC" ] || stop "Nie zwei Bots auf einem Konto. Ist der Bot auf dem Mac aus UND sein Schlüssel in der App gelöscht? Dann: scharf $1 $JA $MAC. Nichts geändert."
  elif [ $ergebnis != 0 ]; then stop "Noch nicht (Gründe darüber). Nichts geändert."; fi

  sag "Der Bot startet neu, damit die Kontrolle vor dem Start noch einmal alles prüft"
  cp -p "$EINSTELLUNGEN" "$EINSTELLUNGEN.vorher.tmp"
  unaufhaltsam
  if [ $ergebnis = 3 ]; then date +%s > "$ETC/bestaetigt"; fi
  # Erst anhalten, dann umstellen, und den Plan von heute verwerfen: Sonst handelte er noch nach dem alten Einsatz (siehe echt_status.py)
  if still systemctl stop "$DIENST" && still einstellungen true "$1" && gilt_noch && still helfer echt_status.py neu_planen && still hochfahren && gilt_noch; then
    [ -f "$ETC/erstmals-scharf" ] || date +%s > "$ETC/erstmals-scharf"
    rm -f "$EINSTELLUNGEN.vorher.tmp"
    sag "SCHARF: Der Bot handelt ab jetzt mit höchstens $1 % des Kontos, an Handelstagen von 9:15 bis 17 Uhr. Ist die Börse gerade offen, geht es in ein paar Minuten los. Zurück: entschaerfen, stoppen oder alles_verkaufen"
    status || true
    return
  fi
  protokoll
  # Zurück auf die Einstellung von vorher. War er da schon scharf, und jemand hat inzwischen entschärft oder angehalten, dann gilt das
  if ! { gilt_noch && still mv "$EINSTELLUNGEN.vorher.tmp" "$EINSTELLUNGEN" && gilt_noch; }; then
    if ! gilt_noch; then sag "In einem anderen Fenster wurde inzwischen entschärft oder angehalten. Das gilt"; fi
    still entwaffnen || true
    rm -f "$EINSTELLUNGEN.vorher.tmp" || true
  fi
  still systemctl stop "$DIENST" || true
  if still hochfahren; then
    ist_scharf || gehoert_ihm           # in den Minuten bis hierher war er scharf und hat vielleicht schon gekauft
    stop "Nicht scharf geschaltet (Grund darüber). Der Bot läuft wieder. Es gilt: $(was_gilt)."
  fi
  gehoert_ihm
  stop "Nicht scharf geschaltet (Grund darüber). Es gilt: $(was_gilt). Der Bot läuft gerade aber auch damit nicht sauber. Ansehen: status"
}

entschaerfen() {
  da ohne
  unaufhaltsam
  if ! still entwaffnen; then
    still systemctl disable --quiet --now "$DIENST" || true
    if laeuft; then stop "Weder die Einstellung ließ sich ändern noch der Dienst beenden. $APP"; fi
    stop "Die Einstellung ließ sich nicht ändern (Platte voll?). Deshalb ist der Bot jetzt ganz aus. Verkauft wurde nichts."
  fi
  if laeuft; then                       # die Einstellung allein gälte erst im nächsten Durchlauf, und gar nicht, wenn er hängt
    still systemctl restart "$DIENST" || stop "Entschärft, aber der Dienst ließ sich nicht neu starten (Grund darüber). Ansehen: status. Hängt der alte Prozess noch: $APP"
    still hochfahren || sag "Er ist entschärft, meldet aber noch keinen sauberen Durchlauf. Ansehen: status"
  fi
  sag "Entschärft: Der Bot handelt nicht mehr. Verkauft wurde nichts. Eine Order, die schon bei Trading 212 liegt, wird dort noch ausgeführt"
  gehoert_ihm
}

stoppen() {                             # der Bot wartet dabei bis zu 50 s auf eine laufende Order (BotEngine.herunterfahren)
  unaufhaltsam
  if [ -f "$EINSTELLUNGEN" ]; then still entwaffnen || sag "ACHTUNG: Die Einstellung ließ sich nicht ändern (Platte voll?). Beim nächsten Start wäre er noch scharf"; fi
  systemctl disable --quiet --now "$DIENST" 2>/dev/null || true
  if laeuft; then stop "Der Dienst lässt sich nicht beenden. $APP"; fi
  vergessen
  sag "Der echte Bot ist aus und bleibt es auch nach einem Neustart des Servers. Beim nächsten Start handelt er erst wieder nach „scharf“"
  if [ -f "$EINSTELLUNGEN" ]; then gehoert_ihm; fi
  waechter
}

alles_verkaufen() {
  [ -d "$ZIEL" ] || stop "Der echte Bot ist nicht eingerichtet."            # nicht „da“: Fehlt nur die Einstellung, schreibt entwaffnen sie neu
  local ergebnis=1
  if exec 8>"$NOTVERKAUF" && ! flock -n 8; then       # zwei zugleich verkauften dieselben Stücke zweimal, beim zweiten Mal auf Kosten eines Menschen
    sag "Ein Notverkauf läuft schon, vielleicht noch aus einer abgerissenen Verbindung. Ich warte, bis er fertig ist, und sehe dann nach"
    flock -w 900 8 || stop "Der andere Notverkauf wird nicht fertig. $APP"
    sag "Er ist fertig. Was er verkauft hat, zeigt gleich: status"
  fi
  unaufhaltsam
  sag "NOTFALL: Verkauft wird jetzt alles, was dem Bot gehört. Meist dauert das eine Minute, bei schlechter Verbindung auch zehn. Stücke eines Menschen bleiben liegen"
  still entwaffnen || true              # ab jetzt kauft er nichts mehr, egal was danach passiert
  still systemctl disable --quiet "$DIENST" || true
  if laeuft; then ergebnis=0; zeig frage_bot kill || ergebnis=$?; fi
  if [ $ergebnis != 0 ] && [ $ergebnis != 2 ]; then         # 1 = keine Antwort. Jede andere Zahl: Das fragende Programm ist selbst gestorben
    sag "Der Bot läuft nicht oder antwortet nicht. Ein eigener Prozess verkauft an seiner Stelle"
    if laeuft; then
      still systemctl kill --signal=KILL "$DIENST" || true    # freundlich beenden dauerte bis zu 90 s, wenn er hängt
      still systemctl stop "$DIENST" || true
    fi
    if laeuft; then stop "Der alte Prozess lässt sich nicht beenden. $APP"; fi
    ergebnis=0; zeig frage_konto notverkauf || ergebnis=$?
  fi
  still systemctl stop "$DIENST" || sag "ACHTUNG: Der Dienst lässt sich nicht beenden. Kaufen kann er nichts mehr"
  vergessen
  if [ $ergebnis = 0 ]; then            # Verkauft wird nach dem Journal. Fehlt es oder ist es leer, „gehörte dem Bot nichts“. Deshalb zählt zuletzt das Depot
    zeig frage_konto rest || ergebnis=$?
    case $ergebnis in 0|2) ;; *) ergebnis=0; sag "ACHTUNG: Ob wirklich nichts mehr daliegt, ließ sich gerade nicht nachsehen (Grund darüber)" ;; esac
  fi
  if [ $ergebnis = 0 ]; then sag "Erledigt. Der Bot ist aus und bleibt es. Bitte zur Sicherheit in der App nachsehen"; return; fi
  if [ $ergebnis = 2 ]; then
    stop "NICHT alles ist verkauft (siehe NOCH OFFEN). Der Bot ist aus. Bitte sofort in der App nachsehen: Liegt dort ein Verkauf, wird er ausgeführt, sobald die Börse öffnet. Liegt dort keiner, hilft nur noch die App: dort verkaufen."
  fi
  stop "Der Notverkauf ging nicht (Grund darüber), der Bot ist aus. $APP"
}

grenze() {
  da
  [[ ${1:-} =~ ^[1-9][0-9]?$ ]] && [ "$1" -le 50 ] || stop "Aufruf: grenze ZAHL $JA. ZAHL ist eine ganze Zahl von 1 bis 50 (Prozent). Nichts geändert."
  [ "${2:-}" = "$JA" ] || stop "Das ändert, wie viel echtes Geld der Bot höchstens einsetzen darf. Hat Dilara zugestimmt? Dann: grenze $1 $JA. Nichts geändert."
  if [ "$1" -gt 10 ]; then
    [ -f "$ETC/erstmals-scharf" ] || stop "Die erste Woche gelten höchstens 10 %. Sie beginnt mit dem ersten „scharf“. Nichts geändert."
    (( $(date +%s) - $(cat "$ETC/erstmals-scharf") >= 7 * 86400 )) ||
      stop "Die erste Woche gelten höchstens 10 %. Sie begann am $(date -d "@$(cat "$ETC/erstmals-scharf")" '+%d.%m.%Y um %H:%M'). Nichts geändert."
  fi
  if ist_scharf && [ "$1" -lt "$(einsatz)" ]; then stop "Der Bot handelt gerade mit $(einsatz) %. Erst: scharf $1 $JA. Nichts geändert."; fi
  echo "$1" > "$GRENZE.tmp"              # erst daneben, dann in einem Zug: Ist die Platte voll, bleibt die alte Zahl stehen
  mv "$GRENZE.tmp" "$GRENZE"
  if ! ist_scharf; then entwaffnen; fi
  sag "Die Grenze ist jetzt $1 %. Der Einsatz selbst ändert sich erst mit: scharf ZAHL $JA"
}

status() {                              # Rückgabewert: 0 = er arbeitet, 1 = er steht oder antwortet nicht, 2 = er meldet einen Fehler
  da ohne
  local ergebnis=0 zeilen
  [ -f "$EINSTELLUNGEN" ] || echo "$OHNE_EINSTELLUNGEN"
  echo "Dienst: $(systemctl is-active "$DIENST" || true), startet mit dem Server: $(systemctl is-enabled "$DIENST" 2>/dev/null || true)," \
       "läuft seit $(systemctl show -p ActiveEnterTimestamp --value "$DIENST"), Neustarts: $(systemctl show -p NRestarts --value "$DIENST")"
  echo "Fassung: $(git -C "$ZIEL" log -1 --format='%h %cs %s')"
  if [ -e "$UMBAU" ]; then echo "ALARM: Der Ordner des Bots ist nur halb umgestellt. Läuft nicht gerade ein aktualisieren, wurde es unterbrochen (Stromausfall?). So startet der Bot nicht. Neu aufbauen: aktualisieren COMMIT"; fi
  if verkauft_gerade; then echo "NOTVERKAUF: läuft gerade noch"; fi
  if antwortet_der_bot; then helfer echt_status.py status < "$DASHBOARD" || ergebnis=$?
  else helfer echt_status.py status < /dev/null || ergebnis=$?; fi
  wacht
  zeilen=$(journalctl -u "$DIENST" --since=-24h --no-pager -q -o cat | { grep -E '\[(WARNING|ERROR|CRITICAL)\]|^WARNUNG|^NICHT GESTARTET|: Main process exited' || true; } | tail -6 | lesbar |
    sed 's/^.*: Main process exited/ABGESTÜRZT/') || zeilen="nicht lesbar"      # so nennt systemd einen Absturz
  echo "Warnungen und Fehler im Log, letzte 24 Stunden (höchstens sechs):"
  sed 's/^/   /' <<<"${zeilen:-keine}"
  return $ergebnis
}

aktualisieren() {
  [ $# = 1 ] || stop "Aufruf: aktualisieren COMMIT"
  da
  local neu alt neue_pakete alte_pakete geaendert lief=nein unterbrochen=nein
  neu=$(commit_holen "$1") || exit 1
  if [ -e "$UMBAU" ]; then              # Dann stimmt nichts von dem, was im Ordner liegt: keine Fassung, keine „von Hand“ geänderte Datei, kein gesunder Bot
    unterbrochen=ja
    read -r alt alte_pakete < "$UMBAU" || stop "$UMBAU ist nicht lesbar. Neu anfangen: entfernen, einrichten COMMIT"
    sag "Das letzte aktualisieren wurde unterbrochen (Stromausfall?). Der Ordner des Bots wird jetzt neu aufgebaut"
  else
    alt=$(git -C "$ZIEL" rev-parse HEAD)
    alte_pakete=$(readlink "$PAKETE/aktuell")
    if [ "$neu" = "$alt" ]; then sag "Diese Fassung liegt schon da (${neu:0:7})"; return; fi
    geaendert=$(git -C "$ZIEL" status --porcelain)
    [ -z "$geaendert" ] || stop "In $ZIEL wurden Dateien von Hand geändert. Erst klären, was das ist: $geaendert"
    if laeuft && ! frage_bot gesund; then    # sonst wäre nachher nicht zu unterscheiden, ob es an der neuen Fassung liegt
      stop "Der Bot meldet gerade einen Fehler oder antwortet nicht. Ansehen: status. Trotzdem aktualisieren: stoppen, aktualisieren, starten, scharf"
    fi
  fi
  sag "Teste ${neu:0:7} neben dem laufenden Bot"
  neue_pakete=$(vorbereiten "$neu") || exit 1
  # Bis hier lief der alte Bot ungestört weiter. Ab jetzt wird nichts mehr aus dem Netz geholt, und eine abgerissene
  # Verbindung (SSH) hält das Skript nicht mehr an. Sonst bliebe der Bot aus.
  unaufhaltsam
  if [ $unterbrochen = nein ]; then     # Auf einer vollen Platte geht schon das nicht. Dann hat der laufende Bot davon nichts gemerkt
    umbau_beginnt "$alt" "$alte_pakete" || { rm -f "$UMBAU"; stop "$UMBAU ließ sich nicht anlegen (Platte voll?). Es bleibt bei ${alt:0:7}."; }
  fi
  if laeuft; then
    lief=ja
    still systemctl stop "$DIENST" || { [ $unterbrochen = ja ] || rm -f "$UMBAU"; stop "Der Dienst ließ sich nicht stoppen. Es bleibt bei ${alt:0:7}."; }
  fi
  if still umschalten "$neu" "$neue_pakete"; then
    if [ $lief = nein ]; then sag "Umgeschaltet auf ${neu:0:7}. Der Bot war aus und bleibt aus."; return; fi
    if still hochfahren; then sag "Läuft mit ${neu:0:7}"; status || true; return; fi
    protokoll
  fi
  sag "Die neue Fassung läuft nicht sauber. Zurück zu ${alt:0:7}"
  still systemctl stop "$DIENST" || true
  umbau_beginnt "$alt" "$alte_pakete" || true           # geht das nicht, trotzdem zurück
  still umschalten "$alt" "$alte_pakete" || { gehoert_ihm; stop "Auch das Zurückschalten ging nicht (Grund darüber). Der Bot ist aus."; }
  if [ $lief = nein ]; then stop "Zurückgenommen. Der Bot war aus und bleibt aus."; fi
  still hochfahren || stop "Zurückgenommen, aber auch die alte Fassung läuft nicht (Grund darüber oder im status). Liegt es am Netz oder an Trading 212, versucht der Dienst es weiter."
  stop "Zurückgenommen. Es läuft wieder ${alt:0:7}."
}

entfernen() {
  [ -d "$ZIEL" ] || stop "Der echte Bot ist nicht eingerichtet."
  if [ -e "$ZIEL/data/journal.db" ] && [ "${1:-}" != "$LIEGT" ]; then       # danach gibt es kein alles_verkaufen mehr
    local titel
    titel=$(helfer echt_status.py gehoert) || titel="unbekannt, das Journal ist nicht lesbar"
    [ -z "$titel" ] || stop "Dem Bot gehört noch etwas in $titel. Erst: alles_verkaufen. Soll es liegen bleiben (verkaufen geht dann nur noch in der App): entfernen $LIEGT. Nichts geändert"
  fi
  stoppen
  rm -f "/etc/systemd/system/$DIENST.service" "$KURZ" "$SCHLUESSEL" "$SCHLUESSEL.neu"
  systemctl disable --quiet --now "$WAECHTER.timer" 2>/dev/null || true     # den Alarm hat „stoppen“ schon abgesagt
  rm -rf "/etc/systemd/system/$WAECHTER.service" "/etc/systemd/system/$WAECHTER.timer" "/var/lib/$WAECHTER"
  systemctl daemon-reload
  local weg
  weg=$(in_den_korb bot)
  git -C "$KLON" worktree move "$ZIEL" "$weg"
  mv "$ETC" "$weg/etc"
  sag "Verschoben nach $weg (samt Journal). Der Schlüssel ist hier gelöscht. Bitte auch in der App löschen: Schlüssel „Server“"
}

befehl=${1:-hilfe}
shift || true
case "$befehl" in
  status)                                       trap - ERR; status ;;      # sein Rückgabewert ist ein Ergebnis und kein Absturz
  pruefen|entschaerfen|stoppen|alles_verkaufen) "$befehl" ;;
  alles-verkaufen|allesverkaufen|notverkauf)    alles_verkaufen ;;         # im Notfall vertippt man sich
  einrichten|schluessel|starten|meine_stuecke|scharf|grenze|aktualisieren|entfernen) allein; "$befehl" "$@" ;;
  hilfe) sed -n '2,/^set /p' "$SKRIPT" | sed '$d; s/^# \{0,1\}//' ;;
  *) stop "Den Befehl „$befehl“ gibt es nicht. NICHTS getan. Im Notfall: sudo echtbot alles_verkaufen. Alle Befehle zeigt: sudo echtbot" ;;
esac
