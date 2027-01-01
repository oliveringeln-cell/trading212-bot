# Teil von probe_echt.sh (dort: „fehler“), nicht allein starten.
#
# Prüft die Probe selbst: Nimmt echtbot.sh und seinen Helfern eine Kontrolle nach der anderen weg und lässt den Fall laufen, der das merken
# muss. Bleibt er grün, hat die Probe eine Lücke. Dass alle Fälle ohne eingebauten Fehler grün sind, zeigt der andere Lauf (probe_echt.sh).

einrichten test_swing
mkdir -p $W/fehler
gefunden=0
uebersehen=()

fehler() {              # $1 = was fehlt, $2 = Datei in server/, $3 = Fall, $4 = daran merkt er es, $5 = Text im Original, $6 = was stattdessen da steht
  local aus
  python3 - "$HIER/server/$2" "$W/fehler/$2" "$5" "$6" <<'EOF'
import pathlib, sys
von, nach, alt, neu = sys.argv[1:]
text = pathlib.Path(von).read_text(encoding="utf-8")
assert text.count(alt) == 1, f"{alt!r} steht {text.count(alt)}-mal in {von}"
pathlib.Path(nach).write_text(text.replace(alt, neu), encoding="utf-8")
EOF
  case "$2" in *.sh) bash -n "$W/fehler/$2" ;; *.py) python3 -c 'import sys; compile(open(sys.argv[1]).read(), "x", "exec")' "$W/fehler/$2" ;; esac      # der Fehler soll etwas weglassen, nicht alles
  if aus=$(EINBAU=$2 bash "$PROBE" fall "$3" 2>&1); then
    uebersehen+=("$1 ($3 blieb grün)"); echo "$(date +%H:%M:%S) NICHT GEFUNDEN: $1"
  elif ! grep -qF -- "$4" <<<"$aus"; then
    uebersehen+=("$1 ($3 scheiterte an etwas anderem)"); echo "$(date +%H:%M:%S) ANDERER GRUND: $1"; tail -25 <<<"$aus"
  else
    gefunden=$((gefunden + 1)); echo "$(date +%H:%M:%S) gefunden: $1"; echo "            $3 sagt: $(grep -F -- "$4" <<<"$aus" | tail -1 | cut -c1-160)"
  fi
}

schritt "Schlüssel"
fehler "Ein Zugang zum Übungskonto wird nicht erkannt" pruefe_echt.py p_schluessel_falsch "erwartet: T212_ENVIRONMENT ist nicht live" \
  'm.append(f"{name} ist nicht {soll}")' 'pass'
fehler "Doppelte Zeilen fallen nicht auf" pruefe_echt.py p_schluessel_falsch "HÄTTE SCHEITERN MÜSSEN: bot schluessel" \
  'm.append(f"{name} steht mehrfach darin")' 'pass'
fehler "Zeilen, die nicht dazugehören, fallen nicht auf" pruefe_echt.py p_schluessel_falsch "HÄTTE SCHEITERN MÜSSEN: bot schluessel" \
  'm.append(f"Zeile {nr} gehört' 'str(f"Zeile {nr} gehört'
fehler "Derselbe Schlüssel wie bei einem anderen Bot" echtbot.sh p_schluessel_doppelt "HÄTTE SCHEITERN MÜSSEN: bot schluessel" \
  'stop "$name steht auch in' ': "$name steht auch in'
fehler "Der Schlüssel des Übungs-Bots" echtbot.sh p_schluessel_doppelt "GRUND, erwartet: steht auch in /opt/tradebot/uebungsbot/.env" \
  'for datei in "$UEBUNG/.env" "$ALT/.env"; do' 'for datei in "$ALT/.env"; do'
fehler "Nur der Name des Schlüssels wird verglichen, nicht das Geheimnis" echtbot.sh p_schluessel_doppelt "HÄTTE SCHEITERN MÜSSEN: bot schluessel" \
  'for name in T212_API_KEY T212_API_SECRET; do' 'for name in T212_API_KEY; do'
fehler "Die Schlüsseldatei dürfen alle lesen" echtbot.sh p_schluessel_gut "FEHLT: test 644 root root" \
  'install -m 600 -o root -g root /dev/stdin "$SCHLUESSEL.neu"' 'install -m 644 -o root -g root /dev/stdin "$SCHLUESSEL.neu"'
fehler "Der Schlüssel steht in der Prozessliste" echtbot.sh p_geheim "SCHLÜSSEL ODER PASSWORT IN ps.txt" \
  'helfer echt_konto.py "$@" < "$SCHLUESSEL"' 'helfer echt_konto.py "$@" "$(cat "$SCHLUESSEL")" < "$SCHLUESSEL"'
fehler "Nach einem harten Absturz steht der Schlüssel im Speicherabbild" tradebot-echt.service p_speicherabbild "SCHLÜSSEL ODER PASSWORT IM SPEICHERABBILD" \
  $'CoredumpFilter=elf-headers\n' ''
fehler "Auf einer vollen Platte zeigt der Notverkauf jede Zeile fürs Log als Fehlerbericht, mit Stückzahlen" echt_konto.py p_platte_voll "GEHEIM: In dieser Ausgabe" \
  '    logging.raiseExceptions = False ' '    pass '
fehler "Keine Warnung ohne PUSH_URL" echtbot.sh p_schluessel_gut "erwartet: WARNUNG: PUSH_URL fehlt" \
  'sag "WARNUNG: PUSH_URL fehlt' ': "WARNUNG: PUSH_URL fehlt'

schritt "Starten"
fehler "Der Port ist belegt" echtbot.sh p_port "erwartet: Port 8011 ist belegt" \
  'stop "Port $PORT ist belegt' ': "Port $PORT ist belegt'
fehler "Das Passwort des Dashboards geht an ein fremdes Programm" echtbot.sh p_port "FEHLT: test ! -e /tmp/probe-echt/fremd.txt" \
  '[ "$pid" != 0 ] && [[ $(ss -Hltnp "sport = :$PORT") == *"pid=$pid,"* ]]' 'true'
fehler "„starten“ lässt den Bot scharf" echtbot.sh p_start_entwaffnet "FEHLT: test true = false" \
  $'  push_da\n  entwaffnen\n' $'  push_da\n'
fehler "Nach einem gescheiterten Start bleibt der Dienst an" echtbot.sh p_start_gestoert "FEHLT: test acti" \
  $'    systemctl disable --quiet --now "$DIENST"\n    stop "Der Bot läuft nicht sauber' $'    stop "Der Bot läuft nicht sauber'

schritt "Die Kontrolle vor jedem Start"
fehler "Der Einsatz liegt über der Grenze" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: der Einsatz ist 50 %" \
  'm.append(f"der Einsatz ist' 'str(f"der Einsatz ist'
fehler "Eine Übungstaktik" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: etf_taktik ist" \
  'm.append(f"etf_taktik ist' 'str(f"etf_taktik ist'
fehler "Der Not-Aus ist aus" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: der Not-Aus steht auf 0 %" \
  'm.append(f"der Not-Aus steht auf' 'str(f"der Not-Aus steht auf'
fehler "Der Bot könnte seine Grenze selbst ändern" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: könnte jemand anderes als root" \
  'return s.st_uid == 0 and not s.st_mode & 0o022' 'return True'
fehler "Der Bot könnte sein Programm und seine Einstellungen selbst ändern" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: könnte jemand anderes als root" \
  ' + fremd_aenderbar(BOT, pakete)' ''
fehler "Der Ordner über dem Bot gehört nicht root allein" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: /opt/tradebot-echt könnte" \
  '(GRENZE, GRENZE.parent, BOT.parent, pakete.parent)' '(GRENZE, GRENZE.parent, pakete.parent)'

fehler "Er startet, obwohl im Journal noch offene Aktien-Trades stehen" pruefe_echt.py p_kontrolle "TROTZDEM, obwohl: offene Trades in AAPL_US_EQ" \
  'm.append(f"im Journal stehen offene Trades' 'str(f"im Journal stehen offene Trades'
fehler "Fehlen im Betrieb die Einstellungen, handelt er Aktien" lauf_echt.py p_einstellung_weg "FEHLT: grep -q strategy_mode" \
  '"settings_getter": geprueft' '"settings_getter": lesen'
fehler "Fehlen im Betrieb die Einstellungen, antwortet er nur noch mit „Fehler 500“ und gilt als tot" lauf_echt.py p_einstellung_weg "GRUND, erwartet: Letzter Fehler" \
  'app.config.load_settings = zum_ansehen' 'app.config.load_settings = geprueft'
fehler "Fehlen im Betrieb die Einstellungen, sagt es niemand" echtbot.sh p_einstellung_weg "GRUND, erwartet: ALARM: Die Einstellungen fehlen" \
  '[ -f "$EINSTELLUNGEN" ] || echo "$OHNE_EINSTELLUNGEN"' 'true'

schritt "Scharf schalten"
fehler "Ohne Dilaras Ja" echtbot.sh p_scharf "HÄTTE SCHEITERN MÜSSEN: bot scharf 10" \
  'stop "Das schaltet den Handel' ': "Das schaltet den Handel'
fehler "Mehr als vereinbart" echtbot.sh p_scharf_worte "erwartet: Vereinbart sind höchstens 10 %" \
  'stop "Vereinbart sind höchstens' ': "Vereinbart sind höchstens'
fehler "Ohne die Frage nach dem Mac" echtbot.sh p_scharf_worte "HÄTTE SCHEITERN MÜSSEN: bot scharf 10 DILARA" \
  'stop "Nie zwei Bots auf einem Konto. Ist' ': "Nie zwei Bots auf einem Konto. Ist'
fehler "Nach dem Anhalten fragt niemand mehr nach dem Mac" echtbot.sh p_mac_wieder_an "HÄTTE SCHEITERN MÜSSEN: bot scharf 10" \
  'rm -f "$ETC/bestaetigt"' 'true'
fehler "Ungeklärte Stücke im Depot" echt_konto.py p_stuecke_fremd "HÄTTE SCHEITERN MÜSSEN: bot scharf" \
  'nein.append(f"Im Depot ist ungeklärt' 'str(f"Im Depot ist ungeklärt'
fehler "Ein anderes Programm handelt mit" echt_konto.py p_zweiter_bot "HÄTTE SCHEITERN MÜSSEN: bot scharf" \
  'nein.append(f"Ein ANDERES Programm' 'str(f"Ein ANDERES Programm'
fehler "Kommt das andere Programm erst nach „scharf“ dazu, sagt es niemand" echt_konto.py p_zweiter_bot "AUSGABE, erwartet: Anderes Programm am Konto: JA" \
  'if fremd else "keins seit' 'if False else "keins seit'
fehler "Eine Order ohne Absender zählt als die eines Menschen" echt_konto.py p_wer_war_das "HÄTTE SCHEITERN MÜSSEN: bot scharf" \
  '_historie(client)[0] if str(o.get("id")) not in eigene and not von_mensch(o)]' '_historie(client)[0] if str(o.get("id")) not in eigene and von_mensch(o) is False]'
fehler "Mehr als 10 % in der ersten Woche" echtbot.sh p_grenze "HÄTTE SCHEITERN MÜSSEN: bot grenze 11" \
  'stop "Die erste Woche gelten höchstens 10 %. Sie begann' ': "Die erste Woche gelten höchstens 10 %. Sie begann'
fehler "Zwei Befehle zugleich" echtbot.sh p_schloss "HÄTTE SCHEITERN MÜSSEN: bot scharf" \
  'flock -n 9 || stop' 'true || stop'
fehler "Schon in Stufe 1 wird gehandelt" echtbot.sh p_handel "FEHLT: test 2 = 0" \
  'einstellungen false "$zahl"' 'einstellungen true "$zahl"'
fehler "Ein Entschärfen im zweiten Fenster geht verloren" echtbot.sh p_entschaerfen_gilt "FEHLT: test active enabled true" \
  'gilt_noch()  { [ ! -e "$HALT" ]; }' 'gilt_noch()  { true; }'
fehler "Im ersten Fenster steht „SCHARF“, obwohl inzwischen entschärft wurde" echtbot.sh p_entschaerfen_gilt "HÄTTE SCHEITERN MÜSSEN: scharf im ersten Fenster" \
  '&& still hochfahren && gilt_noch; then' '&& still hochfahren; then'
fehler "Nach einem neuen Einsatz gilt noch der alte Plan" echtbot.sh p_handel "VERGEBLICH GEWARTET: eval test" \
  ' && still helfer echt_status.py neu_planen' ''

fehler "Ein gescheitertes „scharf“ verschweigt, dass der Bot schon gekauft hat" echtbot.sh p_scharf_gekauft "GRUND, erwartet: Dem Bot gehört noch etwas" \
  $'  gehoert_ihm\n  stop "Nicht scharf geschaltet (Grund darüber). Es gilt' $'  stop "Nicht scharf geschaltet (Grund darüber). Es gilt'
fehler "Ein Kauf, der noch unterwegs ist, wird beim Anhalten verschwiegen" echt_status.py p_kauf_unterwegs "AUSGABE, erwartet: SXRVd_EQ (ein Kauf ist noch unterwegs)" \
  'if kauf and kauf.get("art") == "KAUF":' 'if False:'

schritt "Neue Fassung"
fehler "Sie lief nicht beim Übungs-Bot" echtbot.sh p_fassung "HÄTTE SCHEITERN MÜSSEN: bot aktualisieren" \
  'TAGE=7 ' 'TAGE=0 '
fehler "Jede Zeile im Protokoll zählt als ein Tag" echtbot.sh p_zaehlung "erwartet: Mit diesem Handelscode lief er bisher an 7 Tagen" \
  '| sort -u | wc -l' '| sort | wc -l'
fehler "Auch ein Tag, an dem nur Fehler kamen, zählt als gelaufen" echtbot.sh p_zaehlung "HÄTTE SCHEITERN MÜSSEN: bot aktualisieren" \
  '"HTTP/1.1 200'"'" '"HTTP/1.1 '"'"
fehler "Andere Pakete gelten als derselbe Handelscode" echtbot.sh p_zaehlung "erwartet: Mit diesem Handelscode lief er bisher an 7 Tagen" \
  'HANDELSCODE=(app run.py requirements.txt settings.json watchlist.json)' 'HANDELSCODE=(app run.py settings.json watchlist.json)'
fehler "Sie ist nicht gemergt" echtbot.sh p_fassung "HÄTTE SCHEITERN MÜSSEN: bot aktualisieren" \
  'stop "Commit $1 steht nicht in main' ': "Commit $1 steht nicht in main'
fehler "Jemand hat von Hand etwas geändert" echtbot.sh p_update_rot "HÄTTE SCHEITERN MÜSSEN: bot aktualisieren" \
  'stop "In $ZIEL wurden Dateien von Hand geändert' ': "In $ZIEL wurden Dateien von Hand geändert'
fehler "Sie startet nicht, und es geht nicht zurück" echtbot.sh p_update_kaputt "erwartet: Zurückgenommen. Es läuft wieder" \
  'still umschalten "$alt" "$alte_pakete" ||' 'true ||'
fehler "Nach dem Zurückschalten läuft die alte Fassung mit den neuen Paketen" echtbot.sh p_update_kaputt "FEHLT: test " \
  'still umschalten "$alt" "$alte_pakete" ||' 'still umschalten "$alt" "$neue_pakete" ||'
fehler "Die Verbindung reißt ab, und das Skript stirbt mit" echtbot.sh p_abriss "FEHLT: test" \
  $'Sonst bliebe der Bot aus.\n  unaufhaltsam\n' $'Sonst bliebe der Bot aus.\n'
fehler "Was im zweiten Fenster gestoppt wurde, startet im ersten wieder" echtbot.sh p_zweites_fenster "FEHLT: test active disabled" \
  'systemctl is-enabled --quiet "$DIENST" ||' 'true ||'

fehler "Beim Übungs-Bot lief von Hand geänderter Code" echtbot.sh p_fassung "HÄTTE SCHEITERN MÜSSEN: bot aktualisieren" \
  'stop "Beim Übungs-Bot wurde der Handelscode' ': "Beim Übungs-Bot wurde der Handelscode'
fehler "Nach einem Stromausfall startet er mit halb altem, halb neuem Code" pruefe_echt.py p_strom_weg "HÄTTE SCHEITERN MÜSSEN: sudo systemctl start" \
  'if UMBAU.exists():' 'if False:'
fehler "Nach einem Stromausfall baut „aktualisieren“ den Ordner nicht neu auf" echtbot.sh p_strom_weg "HÄTTE KLAPPEN MÜSSEN: bot aktualisieren" \
  'if [ -e "$UMBAU" ]; then              # Dann stimmt' 'if false; then              # Dann stimmt'

schritt "Notfall und Ausgabe"
fehler "Kein Ersatz, wenn der Bot hängt" echtbot.sh p_haengt "HÄTTE KLAPPEN MÜSSEN: bot alles_verkaufen" \
  'ergebnis=0; zeig frage_konto notverkauf || ergebnis=$?' 'ergebnis=0'
fehler "Die Verbindung reißt im Notverkauf ab, und er stirbt mit" echtbot.sh p_abriss_ssh "MIT DER VERBINDUNG GESTORBEN, oder zu früh fertig: alles_verkaufen" \
  $'  unaufhaltsam\n  sag "NOTFALL' '  sag "NOTFALL'
fehler "Die Verbindung reißt beim Entschärfen ab, und es bleibt auf halbem Weg stehen" echtbot.sh p_abriss_ssh "MIT DER VERBINDUNG GESTORBEN, oder zu früh fertig: entschaerfen" \
  $'  unaufhaltsam\n  if ! still entwaffnen' '  if ! still entwaffnen'
fehler "Die Verbindung reißt beim Stoppen ab, und es bleibt auf halbem Weg stehen" echtbot.sh p_abriss_ssh "MIT DER VERBINDUNG GESTORBEN, oder zu früh fertig: stoppen" \
  $'  unaufhaltsam\n  if [ -f "$EINSTELLUNGEN" ]; then still entwaffnen' '  if [ -f "$EINSTELLUNGEN" ]; then still entwaffnen'
fehler "Nach einem Notverkauf ohne Journal heißt es „Erledigt“, obwohl noch Stücke daliegen" echtbot.sh p_journal_weg "HÄTTE SCHEITERN MÜSSEN: bot alles_verkaufen" \
  'zeig frage_konto rest || ergebnis=$?' 'true'
fehler "Ist die Grenze leer, schreibt das Skript kaputte Einstellungen" echtbot.sh p_kaputte_werte "FEHLT: sudo python3 -c import json" \
  '[[ $zahl =~ ^[1-9][0-9]?$ ]] || zahl=10' 'true'
fehler "Kaputte Einstellungen halten den Notverkauf auf" echt_konto.py p_kaputte_werte "HÄTTE KLAPPEN MÜSSEN: bot alles_verkaufen" \
  'return dict(DEFAULT_SETTINGS)' 'raise'
fehler "Zwei Notverkäufe laufen zugleich" echtbot.sh p_noch_einmal "erwartet: Ein Notverkauf läuft schon" \
  'if exec 8>"$NOTVERKAUF" && ! flock -n 8; then' 'if false; then'
fehler "Stirbt das fragende Programm, verkauft niemand" echtbot.sh p_helfer_stirbt "Der Notverkauf ging nicht" \
  'if [ $ergebnis != 0 ] && [ $ergebnis != 2 ]; then' 'if [ $ergebnis = 1 ]; then'
fehler "Der Notverkauf verkauft auch Stücke eines Menschen" echt_status.py p_verkauf "FEHLT: test 3 " \
  '{"liquidate_all": False}' '{"liquidate_all": True}'
fehler "Eine Stückzahl steht im Status" echt_status.py p_stuecke_etf "GEHEIM: In dieser Ausgabe" \
  'print("Letzter Fehler:", ohne_zahlen(antwort["last_error"]))' 'print("Letzter Fehler:", antwort["last_error"])'

schritt "Der Wächter"
fehler "„starten“ schaltet ihn nicht ein" echtbot.sh p_waechter "erwartet: Wächter: Der Alarm steht auf"   'then waechter an; return 0; fi' 'then return 0; fi'
fehler "„stoppen“ sagt den Alarm nicht ab" echtbot.sh p_waechter "erwartet: Wächter: Kein Alarm gestellt"   $'gehoert_ihm; fi
  waechter
' $'gehoert_ihm; fi
'
fehler "Der Alarm geht gleich aufs Handy, statt zu warten" waechter.py p_waechter "erwartet: Wächter: Der Alarm steht auf"   '{"In": f"{rest}s", "Priority": "high"}' '{"Priority": "high"}'
fehler "Der Zeitgeber weckt ihn nie" tradebot-echt-waechter.timer p_waechter_zeitgeber "VERGEBLICH GEWARTET"   'OnCalendar=*:0/5' 'OnCalendar=2099-01-01'
fehler "Der Kill-Switch gilt nicht als Absicht" waechter.py p_waechter_absicht "FEHLT: test ALARM"   'return knopf["zuletzt"] == "kill"' 'return False'
fehler "Ein Bot, der immer wieder abstürzt, gilt als lebendig" waechter.py p_waechter_schleife "erwartet: Uhr abgestürzt und neu gestartet"   'if leben and haelt_durch else' 'if leben else'
fehler "Ein Fehler bei ihm hält „stoppen“ auf" echtbot.sh p_waechter_ntfy "HÄTTE KLAPPEN MÜSSEN: bot stoppen"   'systemctl restart "$WAECHTER.service" 2>/dev/null || true ' 'systemctl restart "$WAECHTER.service" 2>/dev/null '
fehler "Die geheime Adresse steht in einem Fehlertext" waechter.py p_waechter_ntfy "GEHEIM: In dieser Ausgabe"   '(f"HTTP {e.code}")' '(f"HTTP {e.code} bei {url}")'
fehler "Ein fremdes Programm auf dem Port bekommt das Passwort" waechter.py p_waechter_haengt "DER WÄCHTER FRAGT EIN FREMDES PROGRAMM"   'if pid in ("", "0") or' 'if False and'
fehler "Er sieht die Schlüssel von Trading 212" tradebot-echt-waechter.service p_waechter_darf "DER WÄCHTER DARF ZU VIEL"   'UnsetEnvironment=T212_ENVIRONMENT' '# UnsetEnvironment=T212_ENVIRONMENT'
fehler "Er darf in den Ordner des Bots schreiben" tradebot-echt-waechter.service p_waechter_darf "DER WÄCHTER DARF ZU VIEL"   'ProtectSystem=strict' 'ProtectSystem=no'

schritt "Wegräumen"
# als Letztes, denn dieser Fall räumt ihn wirklich weg
fehler "Der Bot lässt sich wegräumen, obwohl ihm noch Stücke gehören" echtbot.sh entfernen "HÄTTE SCHEITERN MÜSSEN: bot entfernen" \
  'stop "Dem Bot gehört noch etwas in $titel' ': "Dem Bot gehört noch etwas in $titel'

echo
echo "Eingebaut: $((gefunden + ${#uebersehen[@]})), gefunden: $gefunden"
if [ ${#uebersehen[@]} != 0 ]; then printf 'LÜCKE: %s\n' "${uebersehen[@]}"; exit 1; fi
echo "JEDER FEHLER GEFUNDEN"
