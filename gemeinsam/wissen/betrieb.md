# Betrieb

Stand: 2026-12-30 · Wo der Bot gerade läuft: `../stand.md`

## Nie zwei Live-Instanzen
1. Vor einem Start woanders den laufenden Bot beenden und prüfen, dass kein Python-Prozess mehr läuft.
2. Auf jedem Rechner, der nicht handeln soll: `ENABLE_LIVE_TRADING=false` in der `.env` und `auto_start=false`.
3. Neustarts möglichst ohne offene Position. Der Software-Stop wirkt nur, solange der Bot läuft.

## Sperren, die nur ein Mensch löst
Offene Trades verwaltet der Bot in beiden Fällen weiter, er kauft nur nichts Neues. Beide gelten auch nach einem Neustart.

| Datei in `data/` | Bedeutung | Freigabe |
|---|---|---|
| `order_unklar.json` (ab PR #8) | Bei einem Kauf fehlte die Antwort von Trading 212. Vielleicht liegt dort eine Position ohne Stop und ohne Journal-Eintrag | In der App nachsehen. Unbekannte Position verkaufen oder bewusst behalten, offene Order stornieren. Danach Datei löschen |
| `equity_guard.json` mit `"halted": true` | Kill-Switch: Konto 10 % unter dem Hoch | Nur Dilara. Datei löschen oder `halted` auf `false` |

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

## Bevor ein neuer Bot-Stand läuft
Für Übungskonto und Server, vor jedem Neustart mit neuem Code:
1. Alle Tests in `tests/` grün, mindestens `test_engine_paths.py` und `test_swing.py`.
2. **Generalprobe:** `python -m sim.generalprobe --stand <Commit> --plan kurz`. Dauert rund 55 Minuten, braucht kein Konto und muss mit „Alles in Ordnung“ enden. Anleitung: `generalprobe.md`.
3. Nach Änderungen am ETF-Modus dazu die Störungsläufe aus `replay.md` (rund 35 Minuten).

## Kursdaten für das Taktik-Labor (Alpaca)
- Für 1-Minuten-Kerzen (`python -m sim.lab daten`) reicht ein **Alpaca-Paper-Schlüssel**. Ein Live- oder Brokerkonto ist nicht nötig. Der kostenlose Datenzugang liefert IEX-Kurse.
- Variablen: `ALPACA_API_KEY_ID` und `ALPACA_API_SECRET_KEY`, nur in die lokale `.env` (Namen in `.env.example`).
- Ohne Schlüssel nimmt das Labor Yahoo: 1 Minute nur etwa 30 Tage zurück, 5 Minuten etwa 60 Tage.

## Kerzen-Archiv (Olivers PC, seit 2026-12-19)
- Sammelt Kurse dauerhaft: `python -m sim.kerzen holen` (Code `sim/kerzen/archiv.py`, seit 2026-12-27 auf `main`, PR #9). Quelle Yahoo und Wikipedia, kein Schlüssel, kein Broker.
- Inhalt: Watchlist plus Indizes, Index-ETFs (USD und EUR/UCITS), Hebel-ETFs, VIX, EUR/USD in 1m (rund 30 Tage zurück), 5m (60 Tage), 1h (2 Jahre), 1d (ab 1990). Dazu Tageskerzen der S&P-500-Titel von heute, Splits, Dividenden und die S&P-500-Mitgliederliste mit 418 Änderungen seit 1976. **Titel, die vor Dezember 2026 aus dem Index gefallen sind, fehlen** (nachgezählt am 2026-12-29: 526 Titel mit Tageskerzen, das sind die heutigen Mitglieder plus ETFs und Indizes). Wer nur damit eine Aktien-Taktik rechnet, rechnet mit den Überlebenden, das Ergebnis ist also zu gut. Wer ab jetzt herausfällt, wird weiter gesammelt.
- Datenbank `C:\Users\olive\trading212-daten\kerzen.db` (außerhalb der Arbeitsordner, nicht im Repo), Protokoll `kerzen.log` daneben, Sicherungen in `sicherung\`. Der Pfad kommt aus der Umgebungsvariable `KERZEN_DB`, ohne sie nimmt der Code `data/kerzen/kerzen.db`.
- Windows-Aufgabe `trading212-kerzen-archiv`: täglich 23:30, holt verpasste Läufe nach dem Einschalten nach. Sie läuft aus dem Arbeitsordner `oliver-kerzen-archiv`, der deshalb bleiben muss. Lücken entstehen erst, wenn der PC mehr als rund 25 Tage keinen Lauf schafft. Der erste Lauf jedes Monats holt alle Tageskerzen ab 1990 neu und schließt so alte Löcher.
- **Immer über `lesen` lesen, nie direkt mit SQL** (gemessen 2026-12-27): Yahoo rechnet Splits in Tageskerzen ein, in Intraday-Kurse nur teilweise, in Intraday-Volumen nie. Die Umrechnung passiert erst in `lesen`.
- Intraday-Volumen: Yahoo meldet bei älteren Kerzen stellenweise das aufgelaufene Tagesvolumen. Ein mehr als dreimal so großes Volumen ersetzt deshalb kein vorhandenes.
- Was man nicht verwenden sollte, steht in `kerzen-nicht-verwenden.csv` (Fehlspitzen, fehlende Tage, falsche Eröffnungen). Kurz, ab wann Tageskerzen taugen:

  | Titel | brauchbar ab |
  |---|---|
  | SPY, QQQ | Beginn |
  | `^GSPC` | Schluss ab Beginn. Eröffnung erst ab 2008, ohne 2011 bis 2013 (sonst oft der Vortagesschluss) |
  | `^NDX` | Schluss ab Beginn. Eröffnung erst ab 2001 |
  | `^VIX` | 1992 |
  | SXRV.DE, SXR8.DE | 2015. Vor dem 2010-11-01 in USD, bis 2014 viele Tage ohne Handel |
  | EUNL.DE | 2012 |
  | CSPX.L, CNDX.L | Schluss ab 2015, Hoch und Tief unzuverlässig |
  | EURUSD=X | ohne 2008. „Close“ ist der Kurs vom Tagesbeginn |
- Offen: Löcher mitten in einer Yahoo-Antwort werden nicht gemeldet, und es fehlt ein Prüfbefehl „Intraday-Schluss gegen Tagesschluss“ (`aufgaben.md`).
- Stoppen: Aufgabenplanung › `trading212-kerzen-archiv` deaktivieren. Später gehört der Sammler auf den Server (dort geht `yfinance` trotz der 429-Sperre für den Datenhub, `wissen/fallen.md`).

## Papierhandel am Abend (Olivers PC, seit 2026-12-30)
- Fünf virtuelle Konten mit je 1.000 €: Kandidat A, A mit halbem Einsatz, H1, Kandidat D und „Nasdaq-ETF halten“ als Vergleich. Kein Broker, keine Schlüssel, nur Kurse von Yahoo.
- Windows-Aufgabe `trading212-papier`: täglich 23:35, unsichtbar. War der PC aus, holt Windows den Lauf nach. Fehlen Tage, rechnet er sie nach.
- Von Hand (schadet nie, doppelt gerechnet wird nicht):
  ```
  python C:\Users\olive\trading212-daten\papier-abend.py            abrechnen
  python C:\Users\olive\trading212-daten\papier-abend.py bericht    Stand aller Konten
  python C:\Users\olive\trading212-daten\papier-abend.py abgleich   Konten gegen eine Nachrechnung prüfen
  ```
- Daneben liegen `papier\` (Konten, Protokoll `abend.log`, letzte Ausgabe `ausgabe.txt`) und `papier-code\` (fester Stand des Programms, wird nur von Hand erneuert).
- An- und abmelden: `papier-aufgabe.ps1` im selben Ordner, mit `-Weg` abmelden. Die Konten bleiben liegen.
- **Soll ein Konto neu anfangen, muss sein ganzer Ordner weg.** Fehlt nur `konto.json`, gilt der Stand vom Vortag.
- Auf dem Server laufen dieselben Konten im Dienst `tradebot-sim`, sobald `main` nach `sim/paper` gemergt ist (nur auf Olivers Ja). Dann hier abmelden, sonst gibt es zwei Bücher.

## Server `tradebot-1`
- Hetzner, Nürnberg, Ubuntu 24.04. Adresse und Zugang hat Oliver, sie stehen bewusst nicht hier.
- Anmeldung nur per SSH-Schlüssel, Root und Passwort gesperrt, Firewall nur SSH offen, automatische Updates mit Neustart um 02:30 UTC. Nach einem Update startet Ubuntu betroffene Dienste auch einzeln neu, zwischen 6 und 7 Uhr UTC (gesehen am 2026-12-30 um 06:11, alle Bot-Dienste auf einmal). Das liegt vor dem Handel und ist harmlos, steht aber als Neustart im Log.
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
