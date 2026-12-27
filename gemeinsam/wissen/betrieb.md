# Betrieb

Stand: 2026-12-12 · Wo der Bot gerade läuft: `../stand.md`

## Nie zwei Live-Instanzen
1. Vor einem Start woanders den laufenden Bot beenden und prüfen, dass kein Python-Prozess mehr läuft.
2. Auf jedem Rechner, der nicht handeln soll: `ENABLE_LIVE_TRADING=false` in der `.env` und `auto_start=false`.
3. Neustarts möglichst ohne offene Position. Der Software-Stop wirkt nur, solange der Bot läuft.

## Sperren, die nur ein Mensch löst
Offene Trades verwaltet der Bot in allen Fällen weiter, er kauft nur nichts Neues. Alle gelten auch nach einem Neustart. **Ohne Meldung ist nichts zu tun:** `order_unklar.json` liegt bei jedem Kauf ein bis zwei Minuten da und verschwindet von selbst.

| Datei in `data/` und Meldung | Bedeutung | Was du tust |
|---|---|---|
| `order_unklar.json`, Meldung „Kauf … unklar“ oder „Kauf … Einstiege gesperrt“ | Der Bot weiß nicht, ob ein Kauf geklappt hat. Vielleicht liegt beim Broker eine Position ohne Stop. Er sieht jede Minute selbst nach. Erkennt er den Kauf sicher, meldet er „nachgetragen“ und die Sperre ist weg | Kommt kein „nachgetragen“: in der App nachsehen. Offene Kauf-Order stornieren, unbekannte Position verkaufen (oder als deine eintragen, siehe unten). Danach die Datei löschen |
| `order_unklar.json`, Meldung „unbekannte Stücke …“ | In einem Titel der Watchlist liegt beim Broker mehr, als der Bot im Journal hat. Entweder hat jemand von Hand gekauft, oder dem Bot ist ein Kauf entgangen | **Es sind deine:** die Zeile aus der Meldung in `eigene_bestaende.json` speichern, die Sperre löst sich dann von selbst. **Nicht deine:** in der App verkaufen, dann `order_unklar.json` löschen |
| `equity_guard.json` mit `"halted": true` | Kill-Switch: Konto 10 % unter dem Hoch | Nur Dilara. Datei löschen oder `halted` auf `false` |

### Eigene Stücke im selben Konto: `data/eigene_bestaende.json`
Kaufst du von Hand einen Titel, der auf der Watchlist steht, kann der Bot das nicht von einem verpassten Kauf unterscheiden. Er sperrt und meldet. Einmal eintragen genügt, Beispiel: `{"AAPL_US_EQ": 3.5}` (Ticker wie in der Watchlist, Kommazahlen mit Punkt, mehrere Titel mit Komma getrennt).
- Danach zählt nur, was über diese Menge hinausgeht. Der Bot verkauft deine Stücke nicht.
- In einem Titel, in dem schon Stücke liegen, kauft der Bot nichts dazu. Alle anderen Titel handelt er normal.
- Hast du deine Stücke verkauft, den Eintrag wieder herausnehmen.
- Eine unbekannte Position nur behalten und `order_unklar.json` löschen reicht nicht mehr: Nach zwei Durchläufen sperrt der Bot wieder. Früher hat er denselben Titel dann ein zweites Mal gekauft.

## Start
- **Mac:** in der `.venv` `caffeinate -is python run.py`
  Live-Ordner `~/Desktop/trading212-bot`. Gestartet wird per Doppelklick auf `Bot-starten.command`. Das Skript startet den Bot nach jedem Ende nach 15 s neu. Zum Stoppen also erst das Skript beenden (Ctrl+C im Terminal-Fenster), dann prüfen, dass kein `run.py` mehr läuft.
- **Windows:** `.\.venv\Scripts\Activate.ps1`, dann `python run.py`
- **`auto_start`**: bei `true` startet die Engine mit dem Programm, bei `false` erst per Knopf im Dashboard. Wirksam ist der Wert aus `settings.local.json`, sonst aus `settings.json`.
- Python 3.12, `pip install -r requirements.txt`.

## Einstellungen: gemeinsam und je Rechner
- `settings.json` (im Repo): gemeinsame Werte. Das Programm beschreibt sie nie. Änderungen nur per Branch und PR.
- `settings.local.json` (nicht im Repo): nur die Abweichungen dieses Rechners, z. B. `{"auto_start": false}`. Das Dashboard speichert nur hierhin, und nur Werte, die von `settings.json` abweichen.
- Wirksam: Code-Standard (`app/config.py`) ← `settings.json` ← `settings.local.json`. Fehlt die lokale Datei, gilt `settings.json` wie früher.
- Folge: Ändert sich ein Wert in `settings.json` im Repo, gilt er nach dem Pull auf jedem Rechner, der ihn nicht lokal überschreibt.
- Wirksame Werte ansehen: `python settings_trennen.py` (liest nur, solange `--schreiben` fehlt).

## Nicht im Repo
`settings.local.json`, `.env`, `data/` (Journal, Kerzen, Broker-Stops), `.venv/`, Backups. Jeder Rechner hat also sein eigenes Journal. Die `.env` nie über Git oder Chat weitergeben.

## Kursdaten für das Taktik-Labor (Alpaca)
- Für 1-Minuten-Kerzen (`python -m sim.lab daten`) reicht ein **Alpaca-Paper-Schlüssel**. Ein Live- oder Brokerkonto ist nicht nötig. Der kostenlose Datenzugang liefert IEX-Kurse.
- Variablen: `ALPACA_API_KEY_ID` und `ALPACA_API_SECRET_KEY`, nur in die lokale `.env` (Namen in `.env.example`).
- Ohne Schlüssel nimmt das Labor Yahoo: 1 Minute nur etwa 30 Tage zurück, 5 Minuten etwa 60 Tage.

## Kerzen-Archiv (Olivers PC, seit 2026-12-19)
- Sammelt ab jetzt Kurse dauerhaft: `python -m sim.kerzen holen` (Code `sim/kerzen/archiv.py`, Branch `oliver/kerzen-archiv`). Quelle Yahoo und Wikipedia, kein Schlüssel, kein Broker.
- Inhalt: Watchlist plus Indizes, Index-ETFs (USD und EUR/UCITS), Hebel-ETFs, VIX, EUR/USD in 1m (rund 30 Tage zurück), 5m (60 Tage), 1h (2 Jahre), 1d (ab 1990). Dazu Tageskerzen aller heutigen S&P-500-Titel und die S&P-500-Mitglieder- und Änderungsliste.
- Datenbank `C:\Users\olive\trading212-daten\kerzen.db` (außerhalb der Arbeitsordner, nicht im Repo), Protokoll `kerzen.log` daneben. Pfad im Code über `KERZEN_DB`.
- Windows-Aufgabe `trading212-kerzen-archiv`: täglich 23:30, holt verpasste Läufe nach dem Einschalten nach. Lücken entstehen erst, wenn der PC mehr als rund 25 Tage keinen Lauf schafft (Yahoo hält 1m nur 30 Tage).
- Stoppen: Aufgabenplanung › `trading212-kerzen-archiv` deaktivieren. Später gehört der Sammler auf den Server (dort geht `yfinance` trotz der 429-Sperre für den Datenhub, `wissen/fallen.md`).

## Server `tradebot-1`
- Hetzner, Nürnberg, Ubuntu 24.04. Adresse und Zugang hat Oliver, sie stehen bewusst nicht hier.
- Anmeldung nur per SSH-Schlüssel, Root und Passwort gesperrt, Firewall nur SSH offen, automatische Updates mit Neustart um 02:30 UTC.
- Bot in `/opt/tradebot/trading212-bot`, Benutzer `tradebot`, Dienst `tradebot.service` (ausgeschaltet).
- Das Dashboard ist nur über einen SSH-Tunnel erreichbar, nie offen ins Internet stellen.
- Der Server darf das Repo nur lesen.
- `auto_start=false` steht seit 2026-12-14 in `settings.local.json`. `settings.json` entspricht dem Repo, `skip-worktree` ist aufgehoben.

## Umstieg auf `settings.local.json` (einmalig je Rechner, Stand 2026-12-12)
Erst nach dem Merge des PR „settings.json trennen“. Nur auf ausdrückliche Ansage der Person am Rechner. Der Pull selbst ändert `settings.json` nicht, lokale Werte bleiben also erhalten, auch wenn man den Umstieg vergisst. Solange er fehlt, schreibt das Dashboard nach `settings.local.json`, und die alten Abweichungen bleiben in `settings.json` liegen.

**Mac (Dilara, Live):**
1. Möglichst ohne offene Position. Bot beenden, prüfen, dass kein Python-Prozess mehr läuft.
2. Sicherung: `cp settings.json data/settings-vor-umstieg.json`
3. `git status`, dann `git pull`. Bricht der Pull wegen `settings.json` ab: nichts verwerfen, Oliver fragen.
4. `python tests/test_engine_paths.py`, `python tests/test_swing.py`, `python tests/test_settings_split.py`
5. `python settings_trennen.py` zeigt die Abweichungen von `settings.json` gegenüber dem Repo. Ansehen.
6. `python settings_trennen.py --schreiben` schreibt `settings.local.json` und `data/settings_vorher.json`. Endet es mit „ABBRUCH“ oder „ACHTUNG“: hier aufhören, Oliver fragen.
7. `git checkout -- settings.json`
8. `python settings_trennen.py` muss „OK: Wirksame Werte sind genau wie vor dem Umstieg.“ melden. `git status` zeigt `settings.json` nicht mehr als geändert.
9. Bot wie gewohnt starten, im Dashboard Risiko, Kill-Switch, Broker-Stop und auto_start ansehen.

**Server (Oliver, Dienst bleibt aus):**
1. Abweichung vorher ansehen: `git show HEAD:settings.json > /tmp/s.json && diff /tmp/s.json settings.json`. `git diff` zeigt bei `skip-worktree` nichts an. Weicht mehr ab als `auto_start`: aufhören, klären.
2. `git update-index --no-skip-worktree settings.json`
3. Weiter wie Mac ab Schritt 2 (Sicherung bis Prüfung). Erwartet wird genau eine Abweichung: `auto_start false`.
4. Nichts starten.

Zurück, falls nötig: `settings.local.json` in den Papierkorb, `data/settings-vor-umstieg.json` nach `settings.json` kopieren, alte Code-Fassung auschecken.

## Umschaltung Mac → Server (nur wenn Dilara es entscheidet)
1. Möglichst ohne offene Position. Bot auf dem Mac beenden, `auto_start` und Live-Handel dort ausschalten.
2. `data/` vom Mac auf den Server übertragen (Journal, Broker-Stops).
3. `.env` auf dem Server füllt Dilara oder Oliver selbst aus.
4. Dienst einschalten, Dashboard prüfen, erst dann Live-Handel einschalten.
5. `stand.md` und `entscheidungen.md` aktualisieren.

## Geplante Agenten in Dilaras Claude-Konto
Tagesbericht (ca. 9:00) und News-Agent. Den Watchdog-Agenten hat Dilara löschen lassen.
