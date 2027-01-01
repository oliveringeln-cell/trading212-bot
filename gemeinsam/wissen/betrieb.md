# Betrieb

Stand: 2026-12-30 · Wo der Bot gerade läuft: `../stand.md`

## Nie zwei Live-Instanzen
1. Vor einem Start woanders den laufenden Bot beenden und prüfen, dass kein Python-Prozess mehr läuft.
2. Auf jedem Rechner, der nicht handeln soll: `ENABLE_LIVE_TRADING=false` in der `.env` und `auto_start=false`.
3. Neustarts möglichst ohne offene Position. Der Software-Stop wirkt nur, solange der Bot läuft.
4. Beenden mit Strg+C oder über den Dienst, nicht über den Task-Manager. Das Programm wartet dann bis zu 50 Sekunden, bis eine laufende Order fertig ist. Einmal drücken genügt. **Nicht auf dem Mac:** Dort startet `Bot-starten.command` den Bot nach 15 Sekunden neu. Sobald im Fenster „Bot beendet“ steht, noch einmal drücken.

## Neues Konto: `data/` umbenennen
Journal, Stops und Zustand in `data/` gehören zu genau einem Konto. Vor dem Wechsel (z. B. Übungskonto → echtes Konto): Bot beenden, den Ordner `data/` umbenennen, z. B. in `data-uebung-2027-01`, nichts löschen. Dann die neuen Schlüssel eintragen und starten. Der Bot legt `data/` neu an.
- Vergisst es jemand, meldet der Bot einmal am Tag „anderes Konto als bisher“ und handelt nicht. Auch der Kill-Switch verkauft dann nichts nach dem alten Journal. Woran er es merkt: `data/konto.json` enthält je einen Fingerabdruck von Konto und Schlüssel, nie die Nummer oder den Schlüssel.
- **Neue Schlüssel für dasselbe Konto:** Der Bot fragt einmal nach der Kontonummer. Bis Trading 212 sie nennt, handelt er nicht, und auch der Kill-Switch verkauft nichts. Meist sind das Sekunden. Mit unveränderten Schlüsseln braucht er die Nummer nicht.
- `data/konto.json` löschen heißt: „Der Ordner gehört zu dem Konto, dessen Schlüssel gerade in der `.env` stehen.“ Nur tun, wenn das stimmt. Die Kopie daneben (`konto.json.bak`) kann liegen bleiben. Sie gilt nur, wenn die Datei da, aber unlesbar ist.
- Beim Umzug auf einen anderen Rechner mit demselben Konto den ganzen Ordner `data/` mitnehmen, samt `konto.json`.

## Sperren, die nur ein Mensch löst
Offene Trades verwaltet der Bot in allen Fällen weiter, er kauft nur nichts Neues. Alle gelten auch nach einem Neustart. **Ohne Meldung ist nichts zu tun:** `order_unklar.json` liegt bei jedem Kauf ein bis zwei Minuten da und verschwindet von selbst.

| Datei in `data/` und Meldung | Bedeutung | Was du tust |
|---|---|---|
| `order_unklar.json`, Meldung „Kauf … unklar“ oder „Kauf … Einstiege gesperrt“ | Der Bot weiß nicht, ob ein Kauf geklappt hat. Vielleicht liegt beim Broker eine Position ohne Stop. Er sieht jede Minute selbst nach. Erkennt er den Kauf sicher, meldet er „nachgetragen“ und die Sperre ist weg | Kommt kein „nachgetragen“: in der App nachsehen. Offene Kauf-Order stornieren, unbekannte Position verkaufen (oder als deine eintragen, siehe unten). Danach die Datei löschen |
| `order_unklar.json`, Meldung „unbekannte Stücke …“ | In einem Titel der Watchlist liegt beim Broker mehr, als der Bot im Journal hat. Entweder hat jemand von Hand gekauft, oder dem Bot ist ein Kauf entgangen | **Es sind deine:** die Zeile aus der Meldung in `eigene_bestaende.json` speichern. Hast du kurz vorher Stücke des Bots verkauft, gehören dir so viele mehr, also die Zahl erhöhen. **Nicht deine:** in der App verkaufen. In beiden Fällen löst sich die Sperre nach ein paar Minuten von selbst |
| `equity_guard.json`, Meldung „NOT-AUS“ oder „Not-Aus-Datei unlesbar“ | Das Konto liegt zwei Durchläufe hintereinander 10 % unter seinem Hoch. Oder die Datei ist leer oder kaputt, dann sperrt der Bot zur Sicherheit | Nur Dilara. Datei löschen, dann zählt das Hoch ab dem heutigen Stand neu. Nur `halted` auf `false` setzen reicht nicht, solange das Konto unter der Grenze liegt. Die `.bak` daneben ist die vorige Fassung, sie sperrt nichts |

Auszahlungen zählen beim Not-Aus und bei der Tagesgrenze wie ein Verlust, der Bot kann das nicht unterscheiden.

### Eigene Stücke im selben Konto: `data/eigene_bestaende.json`
Kaufst du von Hand einen Titel, der auf der Watchlist steht, kann der Bot das nicht von einem verpassten Kauf unterscheiden. Er sperrt und meldet. Trage deine Stückzahl ein, nur deine eigenen, nicht die Gesamtzahl aus der App. Beispiel: `{"AAPL_US_EQ": 3.5}` (Ticker wie in der Watchlist, Kommazahlen mit Punkt, mehrere Titel mit Komma getrennt). Danach verkauft der Bot deine Stücke nicht, und in diesem Titel kauft er nichts dazu. Alle anderen Titel handelt er normal.

Am einfachsten bleibt: in Titeln der Watchlist nicht selbst handeln, solange der Bot läuft. Sonst gilt:
- **Du kaufst oder verkaufst eigene:** danach sofort die neue Zahl speichern, bei 0 den Eintrag herausnehmen. Solange ein Titel der Watchlist dort steht, kauft der Bot ihn nicht, auch wenn du keine Stücke mehr hast. Die Datei zu löschen wirkt genauso wie `{}`. Bis dahin rechnet der Bot mit der alten Zahl. Fehlen deshalb Stücke, meldet er sich nach zehn Durchläufen.
- **Du verkaufst Stücke des Bots:** zuerst in der App seinen Stop stornieren, dann verkaufen, dann die Datei speichern, auch wenn sich darin nichts ändert. Der Bot trägt sie aus. Verkaufst du genau so viele, wie er hat, versteht er es auch ohne die Datei. Hast du gar keine eigenen, brauchst du die Datei nie. Bis er den Verkauf in der Order-Historie sieht, legt er keinen neuen Stop in den Markt und schützt den Rest selbst. Meist sind das ein bis zwei Minuten.
- **Der Bot verkauft gerade** (Meldung „Verkauf … wartet“): nicht zusätzlich in der App verkaufen.
- In den 10 Minuten nach dem Speichern ist der Bot vorsichtig. Er verkauft nur, was über deine Zahl hinausgeht, auch beim Kill-Switch, und zieht seinen Stop im Markt nicht nach. Danach verkauft er seine Stücke ganz, auch wenn deine Zahl zu hoch ist: Lag sein Stop bis eben über allen im Markt, hat sie niemand verkauft. Speichere deshalb nie eine alte Zahl neu, wenn du gerade eigene verkauft hast: Der Bot hielte den Verkauf für einen seiner Stücke, trüge sie aus und ließe sie ohne Stop liegen.
- Eine unbekannte Position behalten und nur `order_unklar.json` löschen reicht nicht: Nach zwei Durchläufen sperrt der Bot wieder.

## Wo die Meldungen ankommen
Auf den Bildschirm kommen sie nur auf dem Mac. Unter Windows und auf dem Server stehen sie allein in `data/notifications.jsonl` und im Log. Dort muss also jemand nachsehen, am besten einmal am Tag, solange es noch keine Meldung aufs Handy gibt (PR #16). Startet der Bot dort mit dem Rechner (`auto_start`), sieht auch einen gescheiterten Start sonst niemand.

## Meldungen, die sich meist von selbst erledigen
| Meldung | Bedeutung | Was du tust |
|---|---|---|
| „Daily-Drawdown-Limit erreicht“, „heute keine neuen Einstiege“ | 3 % Tagesverlust. Der Startwert vom Morgen steht in `data/tagesstart.json` und übersteht einen Neustart | Nichts, am nächsten Tag (Berliner Zeit) geht es weiter. Früher nur auf Dilaras Ansage: Datei löschen und Bot neu starten |
| „Einstellungen fehlerhaft“, „Watchlist fehlerhaft“ | `settings.json`, `settings.local.json` oder `watchlist.json` ist nicht lesbar, z. B. `0,75` statt `0.75` oder ein Konflikt nach `git pull`. Offene Trades laufen mit den letzten gültigen Werten weiter, neue Einstiege ruhen | Die Stelle aus der Meldung korrigieren. Kein Neustart nötig |
| „Verkauf … wartet“, „Verkauf … unklar“ | Der Verkauf ist gesendet, aber noch nicht ausgeführt, oder die Antwort fehlte. Der Bot sieht jede Minute nach und sendet keinen zweiten | Meist nichts. Bleibt es länger als eine Stunde so: in der App nachsehen |
| „Verkauf … klappt nicht“ | Trading 212 lehnt den Verkauf ab. Der Bot versucht es jede Minute wieder | In der App nachsehen, notfalls dort verkaufen. Der Bot merkt das und schließt den Trade im Journal |
| „Verkauf … klappt nicht“ mit „Im Depot liegen … Stück, erwartet waren …“ | Es ist weniger da, als der Bot verkaufen will. Er weiß noch nicht, ob sein Stop schon verkauft hat (dann gehört der Rest dir) oder ob du Stücke von ihm verkauft hast (dann gehört der Rest ihm) | Meist nichts, nach ein bis zwei Minuten steht es in der Order-Historie. Findet er zehn Durchläufe lang nichts, verkauft er den Rest |
| „Verkauf … nur zum Teil ausgeführt“ | Den Rest der Order hat Trading 212 verworfen | Nichts, der Bot verkauft den Rest im nächsten Durchlauf |
| „… von Hand verkauft“ | Jemand hat in der App Stücke des Bots verkauft. Er hat sie ausgetragen, sein Stop gilt für den Rest | Nichts |
| „in … fehlen Stücke“ | Seit zehn Durchläufen liegt weniger im Depot, als der Bot erwartet, und die Historie erklärt es nicht | Wie es in der Meldung steht: Zahl in `eigene_bestaende.json` berichtigen oder den Rest in der App verkaufen |
| „… fehlt im Depot“ | Trading 212 zeigt die Position nicht. Der Stop dazu liegt aber noch im Markt, oder laut Kontostand steckt noch Geld in Wertpapieren | In der App nachsehen. Meist ist es eine Störung, der Trade bleibt offen |
| „Aktiensplit …“ | Andere Stückzahl bei gleichem Wert. Journal und Stop sind angepasst | Nichts |
| „Kauf … berichtigt“ | Beim Kauf war die Order-Historie gestört, der Bot hat die Stückzahl aus dem Depot geschätzt. Jetzt steht die wirkliche Zahl im Journal | Nichts. Die übrigen Stücke sind deine und gehören in `eigene_bestaende.json` |
| „Trend-Ausstieg … heute nicht geprüft“ | Yahoo liefert keine aktuellen Tageskerzen. Der Stop gilt weiter | Nichts |
| „anderes Konto als bisher“ | Die Schlüssel in der `.env` gehören zu einem anderen Konto als `data/` | Siehe „Neues Konto“ oben |
| „Kontonummer fehlt, der Bot ruht“ | In der `.env` stehen neue Schlüssel, oder `data/konto.json` ist samt Kopie kaputt, und Trading 212 nennt die Kontonummer gerade nicht. Der Bot weiß nicht, ob `data/` zu diesem Konto gehört. Er handelt nicht. Bei neuen Schlüsseln verkauft auch der Kill-Switch nichts. Offene Trades schützt nur der Stop im Markt, Trades ohne Stop nennt die Meldung | Meist eine Störung, er fragt jede Minute wieder. Bleibt es länger als eine Stunde so: in der App nachsehen, ob der Schlüssel noch gilt. Ist es sicher dasselbe Konto: `data/konto.json` löschen |
| „Uhr des Rechners geht falsch“ | Sie weicht mehr als 100 Sekunden von der Uhr bei Trading 212 ab. Der Bot kauft dann nichts, der ETF-Modus handelt gar nicht | Uhr automatisch stellen lassen. Danach geht es von selbst weiter |
| „Kauf nicht möglich“ | In `data/` lässt sich nichts speichern (Platte voll, keine Rechte). Dann kauft der Bot nichts | Ursache beheben |
| „Journal nicht beschreibbar“ | Gekauft ist, aber `data/journal.db` ist gerade gesperrt (in einem anderen Programm offen, Platte voll) | Anderes Programm schließen. Der Bot trägt den Kauf nach |

Nur im Dashboard, ohne Meldung: **„Tagesdaten veraltet“** heißt, Yahoo liefert für den Titel (oder den Index) keine Kerze vom letzten Handelstag. Der Bot kauft dann nicht und fragt alle 15 Minuten neu. Steht das bei allen Titeln länger als einen Tag: Yahoo ist gestört, oder die Börse hatte einen außerordentlichen freien Tag.

## Kill-Switch und Pause
- Der Kill-Switch stoppt den Bot und verkauft alles, was im Journal offen ist. Steckt der Bot gerade in einem Kauf, wartet der Knopf bis zu 90 Sekunden auf das Ergebnis. Einmal drücken genügt. Ausnahme: Hast du in den 10 Minuten davor `eigene_bestaende.json` gespeichert, kann ein zweiter Druck nötig sein. Das steht dann in der Antwort.
- Solange im Dashboard „Kill-Switch läuft“ steht, das Programm nicht beenden. Danach steht dort das Ergebnis.
- Nennt die Antwort Fehler („läuft noch“, „ungeklärt“, „noch nicht ausgeführt“, „schon unterwegs“, „nicht gesendet“, „keinen Stop im Markt“, „Stop ließ sich nicht stornieren“): in der App nachsehen und dort zu Ende bringen. Nach dem Kill läuft kein Bot mehr, der später noch aufräumt. Der Fehler steht bis zum nächsten Start im Dashboard.
- Verkauft wird nur, was sicher dem Bot gehört. Liegt weniger da, als er erwartet, sendet er nichts und sagt es: Es könnten deine Stücke sein.
- Ist `data/journal.db` beschädigt oder gesperrt, gilt dasselbe: Titel mit Stop im Markt, im ETF-Modus den ETF ohne deine bestätigten Stücke. Die Meldung „Journal nicht lesbar“ nennt sie. Den Rest in der App verkaufen.
- **Kill und Pause gelten auch nach einem Neustart** (`data/schalter.json`, ab dem Update vom 2026-12-28). Nach einem Kill bleibt der Bot aus, auch mit `auto_start: true`, bis jemand im Dashboard auf Start drückt. Nach einer Pause startet er pausiert.
- Nach dem Druck auf Pause kann ein Kauf, der gerade läuft, noch bis zu einer Minute später durchgehen. Er steht dann mit Stop im Journal.
- Steht nach einem schnellen Start im Dashboard „Nicht gestartet: Der alte Durchlauf läuft noch“: nach einer Minute noch einmal starten.
- Warum der Bot gerade nichts kauft (Pause, Tagesgrenze, Not-Aus, Sperre), steht im Dashboard.

## Stückzahlen
- Der Bot kauft auch Bruchteile (ab der Bot-Härtung vom 2026-12-27), zuerst auf 0,01 Stück genau. Wie fein ein Titel wirklich geht, sagt Trading 212 nur, wenn es eine Order ablehnt. Der Bot merkt sich das in `data/stueckelung.json`. Die Datei darf gelöscht werden, er lernt es neu.
- Orders unter 1 € lehnt Trading 212 ab, der Bot sendet sie nicht.

## Start
- **Mac:** in der `.venv` `caffeinate -is python run.py`
  Live-Ordner `~/Desktop/trading212-bot`. Gestartet wird per Doppelklick auf `Bot-starten.command`. Das Skript startet den Bot nach jedem Ende nach 15 s neu. Zum Stoppen also zweimal Ctrl+C im Terminal-Fenster: Das erste beendet den Bot, das zweite (sobald dort „Neustart in 15 Sekunden“ steht) das Skript. Dann prüfen, dass kein `run.py` mehr läuft.
- **Windows:** `.\.venv\Scripts\Activate.ps1`, dann `python run.py`
- **`auto_start`**: bei `true` startet die Engine mit dem Programm, bei `false` erst per Knopf im Dashboard. War beim Programmende noch ein Trade offen oder eine Order unterwegs, meldet das Programm es dann beim Start. Wirksam ist der Wert aus `settings.local.json`, sonst aus `settings.json`.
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
- Anmeldung nur per SSH-Schlüssel, Root und Passwort gesperrt, Firewall nur SSH offen, automatische Updates mit Neustart um 02:30 UTC.
- Bot in `/opt/tradebot/trading212-bot`, Benutzer `tradebot`, Dienst `tradebot.service` (läuft seit 2026-12-14 ohne Handel, siehe `../stand.md`).
- Das Dashboard ist nur über einen SSH-Tunnel erreichbar, nie offen ins Internet stellen.
- Der Server darf das Repo nur lesen.
- `auto_start=false` steht seit 2026-12-14 in `settings.local.json`. `settings.json` entspricht dem Repo, `skip-worktree` ist aufgehoben.

## Übungs-Bot (Spielgeld, Übungskonto von Trading 212)
Handelt die beste bisher bekannte Taktik (`strategy_mode: etf`, `h1_bremse`, halber Einsatz) mit echten Orders im Übungskonto. Er hat einen eigenen Ordner, ein eigenes Journal und eigene Schlüssel und kann kein echtes Geld benutzen: Vor jedem Start prüft `server/pruefe_uebung.py` Adresse und Modus.
- **Immer nur an einer Stelle.** Zwei Übungs-Bots auf einem Konto stören sich genauso wie zwei echte. Wo er gerade läuft: `../stand.md`.
- Er handelt höchstens einmal am Tag, an Xetra-Tagen zwischen 09:15 und 17:00. An den meisten Tagen passiert nichts, weil sich das Ziel nicht genug bewegt hat.
- Er hat absichtlich keinen Stop im Markt. Die Taktik steigt über den Tagesschluss aus.

**Auf Olivers PC** (Ordner `C:\Users\olive\trading212-daten`, nicht im Repo): starten mit `uebungsbot-starten.cmd`, ansehen mit `uebungsbot-status.py` oder http://127.0.0.1:8010. Schlüssel nur in `uebungskonto.env`.

**Auf dem Server** (Ordner `/opt/tradebot/uebungsbot`, Dienst `tradebot-uebung`, Dashboard Port 8010 nur über den SSH-Tunnel). Alles läuft über `server/uebungsbot.sh`, jeder Schritt nur auf Olivers Ansage:

| Befehl | Was passiert |
|---|---|
| `pruefen`, `status` | nur ansehen |
| `einrichten COMMIT` | Ordner, Python-Umgebung, Tests, Dienst. Startet nichts. `COMMIT` muss in `main` stehen, sonst `ungemergt` dahinter schreiben |
| `schluessel < DATEI` | trägt die Zugangsdaten ein, nimmt nur Übungskonten an |
| `einspielen < DATEI.tar` | übernimmt Journal und Zustand von einem anderen Rechner |
| `starten`, `stoppen` | gilt auch nach einem Neustart des Servers. Beim Stoppen wartet der Bot bis zu 50 Sekunden auf eine laufende Order |
| `aktualisieren COMMIT` | Vorher auf dem PC die Umstiegsprobe laufen lassen (`generalprobe.md`). Testet die neue Fassung neben dem laufenden Bot, schaltet dann um. Läuft sie nicht, geht es von selbst zurück zur alten, auch zu ihren Paketen. „Läuft“ heißt: ein Durchlauf ohne Fehler binnen 180 Sekunden. Sind Yahoo oder Trading 212 gerade dann gestört, schaltet es auch eine gute Fassung zurück. Dann noch einmal aufrufen |
| `entfernen` | verschiebt alles nach `/opt/tradebot/papierkorb`, löscht nichts |
| `lesezugang < DATEI.pub`, `lesezugang_weg` | trägt einen eigenen SSH-Schlüssel ein, der nur nachsehen darf, oder nimmt ihn wieder heraus |
| `plan < DATEI.csv`, `plan_weg` | richtet den Fahrplan des Übungslaufs ein oder stellt ihn ab |
| `waechter`, `waechter_weg` | schaltet den Alarm aufs Handy ein oder ab (unten, „Wächter“) |

**Lesezugang:** Für alles andere braucht es Olivers Passphrase, sie gilt 4 Stunden. Damit der Bot trotzdem alle paar Stunden angesehen wird, gibt es einen zweiten Schlüssel ohne Passphrase. Er hängt auf dem Server fest an `server/nur_lesen.sh` und kann genau zwei Dinge: `status` (Dienste, Stand des Übungs-Bots, letzte Warnungen, kein Kontostand) und `daten` (Kopie von `data/` für das Zeugnis, ohne `.env`). Für den echten Bot gibt es dasselbe als `status-echt` und `daten-echt` (unten). Starten, stoppen, ändern oder einen Tunnel öffnen geht damit nicht. Angelegt wird er nur auf Olivers Ansage. Drei Dinge zum Merken: In der Kopie von `data/` stehen Kontostände (Spielgeld), sie gehört nie ins Repo. Nach `aktualisieren` läuft weiter die alte Fassung von `nur_lesen.sh`, bis `lesezugang` noch einmal aufgerufen wird. Und `entfernen` nimmt den Schlüssel nicht mit heraus, das macht `lesezugang_weg`.

**Fahrplan:** Für das Zeugnis wechselt der Einsatz an sieben Abenden, und dreimal wird der Bot mit Absicht gestört (`uebungslauf.md`). Ohne Fahrplan müsste Oliver dafür jedes Mal den Server freigeben. In `server/uebung_plan.csv` stehen die Zeiten, `server/uebung_plan.py` macht zu jeder Zeit genau diesen einen Punkt: den Einsatz umstellen (nie über 50 %, nie während des Handels), den Bot mitten in einer Order abwürgen, ihm das Internet nehmen, den Kill-Switch drücken und am nächsten Tag Start.
- Kein Punkt läuft zweimal. War der Server gerade aus, fällt eine Störung aus.
- Eine Kaufsperre löst er nur, wenn ein Mensch die Stücke des Bots in der App verkauft hat. Jede andere bleibt, da muss jemand nachsehen.
- **Ein Mensch geht vor.** Drückt nach dem Kill-Switch des Plans jemand im Dashboard irgendeinen Knopf, lässt der Plan seinen „Start“ aus. Hat jemand den Einsatz von Hand geändert, rührt der Plan ihn nicht mehr an, bis die Zeile dazu in `data/stoerungen.csv` steht.
- Der Plan löst ab dem 15. Januar jeden Morgen die Sperre nach dem Verkauf eines Menschen. Es ist also egal, an welchem Tag der Mensch verkauft.
- Will die Taktik wochenlang 0 %, gibt es keine Orders. Dafür kennt der Plan den Punkt `Taktik halten_nasdaq` und zurück `Taktik h1_bremse`. Er geht erst, wenn der Bot diese Übungstaktik kennt (PR #54). Ein fertiger Plan damit ist `server/uebung_plan_halten.csv` (Tabelle in `uebungslauf.md`).
- Was er gemacht hat, zeigt `status`. Ganz steht es auf dem Server in `/var/lib/tradebot-uebung-plan/erledigt.csv`. Ob der Bot richtig reagiert hat, beurteilt er nicht: Das trägt danach jemand in `data/stoerungen.csv` ein.
- Eingerichtet und geändert wird er nur auf Olivers Ansage. Neuer Plan: Datei ändern, `plan` noch einmal aufrufen. Nach `aktualisieren` läuft weiter die alte Fassung des Skripts, bis `plan` noch einmal aufgerufen wird.

Den Dienst `tradebot`, seinen Klon und die Papier-Simulation fasst das Skript nicht an, es hat einen eigenen Klon (`uebungsbot-klon`). `server/probe.sh` spielt alle Befehle auf einem Wegwerf-Rechner bei GitHub durch, auch die Fälle, die scheitern müssen (rote Tests, fehlendes Paket, kaputte Fassung, Absturz, abgerissene Verbindung, falsche oder doppelte Schlüssel).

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

## Echter Bot auf dem Server (ECHTES GELD, noch nicht eingerichtet)
Dieselbe Taktik wie beim Übungs-Bot, aber im echten Konto. Ob und wann es losgeht, entscheidet nur Dilara (`../entwuerfe/echtgeld-auf-dem-server.md`). Alles läuft über `server/echtbot.sh`: Dienst `tradebot-echt`, Ordner `/opt/tradebot-echt`, eigener Benutzer, eigenes leeres Journal, Dashboard Port 8011 nur über den SSH-Tunnel.
- **Zwei Stufen.** Nach `starten` sieht er Konto, Depot und Ziel, handelt aber nicht. Erst `scharf` schaltet den Handel ein. Nach `stoppen`, `starten` und `alles_verkaufen` gilt immer wieder Stufe 1. Einen Absturz und einen Neustart des Servers übersteht „scharf“.
- **Von selbst scharf werden kann er nicht,** auch nicht über das Dashboard. Code, Einstellungen und Schlüssel gehören root, ändern kann sie nur das Skript.
- **Vor jedem Start** prüft `server/pruefe_echt.py`: echtes Konto, ETF-Modus, `h1_bremse`, Einsatz nicht über der Grenze, Not-Aus bei 10 %, Dashboard nur lokal, und außer root kann niemand das Programm ändern. Passt etwas nicht, startet der Dienst nicht, und aufs Handy kommt „NICHT GESTARTET“. Die Einstellungen prüft er danach in jedem Durchlauf neu (`server/lauf_echt.py`): Passen sie nicht mehr, gelten die letzten guten weiter, und aufs Handy kommt „Einstellungen fehlerhaft“. Dann hilft `entschaerfen`, das legt sie neu an. **Nicht neu starten:** Ohne gute Einstellungen bleibt er danach aus.
- **Neue Fassungen** nimmt das Skript nur aus `main`, und nur wenn derselbe Handelscode (`app/`, `run.py`, `requirements.txt`, `settings.json`, `watchlist.json`) vorher an 7 Tagen beim Übungs-Bot lief. Das liest es aus dessen Git-Verlauf und Protokoll. Eine Ausnahme gibt es mit Absicht nicht.

### Der Umschalttag
Voraussetzung: Urteil SAUBER und Dilaras Ja. Am besten abends nach 17:30 Uhr oder am Wochenende. `SERVER` steht für Olivers Anmeldung. **PC** heißt: Git Bash auf Olivers PC, im Ordner `/c/trading212-bot` (PowerShell kennt das `<` nicht). **Server** heißt: vorher mit `ssh SERVER` angemeldet.

**Eine Woche vorher:**
- **Meldungen aufs Handy:** Beide installieren „ntfy“ und abonnieren dasselbe lange, zufällige Thema, ein anderes als beim Übungs-Bot (`.env.example`). Probe: `curl -d Probe https://ntfy.sh/THEMA` muss auf beiden Handys ankommen. Welche Einstellung je Handy dafür nötig ist, steht weiter unten bei „Wächter einschalten“, Schritt 1.
- **Zählt der Server die Tage?** Skript hinüberkopieren wie in Schritt 4 und nur `bash echtbot.sh pruefen` aufrufen. Das ändert nichts.
- **`COMMIT` bestimmen:** ein Stand von `main` mit demselben Handelscode wie beim Übungs-Bot (dort an mindestens 7 Tagen gelaufen), der dieses Skript schon enthält. Meist ist es der neueste: `git fetch origin && git rev-parse --short origin/main`. Sagt das Skript „erst an 0 Tagen“, hat sich der Handelscode seitdem geändert. Der letzte Stand davor: `git log --first-parent -1 --format=%h^ origin/main -- app run.py requirements.txt settings.json watchlist.json`.

| | Wer, wo | Was |
|---|---|---|
| 1 | Dilara, Mac | Bot beenden: im Fenster von `Bot-starten.command` Strg+C, und **noch einmal Strg+C**, sobald dort „Neustart in 15 Sekunden“ steht. Sonst läuft er gleich wieder. Hält er noch eine Position: in der App erst seinen Stop löschen, dann verkaufen |
| 2 | Dilara, App | Den Schlüssel des Macs löschen. Danach kann der Mac nicht mehr handeln, auch wenn ihn jemand aus Versehen startet. Alles Geld für den Bot jetzt einzahlen: Späteres Abheben zählt beim Not-Aus wie ein Verlust |
| 3 | Dilara, App | Neuen Schlüssel „Server“ anlegen, nur für die Adressen des Servers (IPv4 und IPv6, Oliver findet sie mit `ssh SERVER ip -brief address show scope global`), mit allen Rechten zum Lesen und dem Recht für Orders, ohne Pies. Das Secret zeigt die App nur einmal. Beides geht direkt an Oliver, am besten tippt Dilara es selbst in die Datei aus Schritt 5. Nie per Chat, Mail oder Bildschirmfoto |
| 4 | Oliver, PC | `git fetch origin`, `git show origin/main:server/echtbot.sh > /tmp/echtbot.sh`, `scp /tmp/echtbot.sh SERVER:`. Auf dem Server dann `bash echtbot.sh pruefen` und `bash echtbot.sh einrichten COMMIT`. Das dauert ein paar Minuten und startet nichts |
| 5 | Oliver, PC | Die Datei `echt.env` anlegen, **nie im Ordner des Repos**, sondern mit `notepad 'C:\Users\olive\trading212-daten\echt.env'`. Darin stehen `T212_ENVIRONMENT=live`, `ENABLE_LIVE_TRADING=true`, `T212_API_KEY=…`, `T212_API_SECRET=…` und `PUSH_URL=https://ntfy.sh/THEMA`, sonst nichts. Eintragen: `ssh SERVER sudo echtbot schluessel < /c/Users/olive/trading212-daten/echt.env`. Danach löschen mit `rm /c/Users/olive/trading212-daten/echt.env`, der Explorer schöbe sie nur in den Papierkorb |
| 6 | Oliver, Server | `sudo echtbot starten`. Jetzt läuft er in Stufe 1. In der Zeile „Wächter:“ muss stehen, bis wann der Alarm gestellt ist. Die Kopie `echtbot.sh` aus Schritt 4 löschen, ab jetzt gilt nur noch `sudo echtbot` |
| 7 | beide | Die Ausgabe mit der App vergleichen. Kam aufs Handy „ETF-Modus: kein Handel mit echtem Geld“? (Darin steht, man solle `etf_echtgeld` umstellen. Nie von Hand, das macht Schritt 8 und prüft dabei alles.) Liegen Stücke im Depot, die Dilara gehören: `sudo echtbot meine_stuecke ALLES-DAVON-GEHOERT-MIR`. Die verkauft der Bot nie |
| 8 | Oliver, Server, **nur auf Dilaras Ansage im Chat** | `sudo echtbot scharf 10 DILARA-HAT-JA-GESAGT`. Das Skript fragt dann nach dem Mac und nennt den ganzen Befehl. Den erst abschicken, wenn Dilara beides bestätigt hat: Bot aus, Schlüssel gelöscht |
| 9 | Oliver | `../stand.md` und `../entscheidungen.md` nachtragen. Lesezugang erneuern (unten) |

### Die Tage danach
- **Die erste Order** kommt am nächsten Handelstag gegen 9:20 Uhr, und nur wenn die Taktik dann investiert sein will.
- **Jeden Handelstag um 17:45 Uhr** kommt „Tagesmeldung, alles normal“ aufs Handy. Steht dort „WARNUNG“ oder kommt bis 18 Uhr nichts: `sudo echtbot status`.
- **Jeden Abend** `ssh SERVER sudo echtbot pruefen`. Ganz unten muss stehen „Anderes Programm am Konto: keins“. Steht dort „JA“, handelt noch ein anderer Bot: `sudo echtbot entschaerfen`, und in der App jeden Schlüssel außer „Server“ löschen. Das Zeugnis aus dem Übungslauf kann diese Kontrolle noch nicht übernehmen, es nimmt nur das Übungskonto an.
- **Einsatz und Not-Aus rechnen mit dem ganzen Konto,** also auch mit Aktien, die Dilara selbst gehören.
- **Nach einer Woche,** wieder nur auf Dilaras Ansage: `sudo echtbot grenze 50 DILARA-HAT-JA-GESAGT` und `sudo echtbot scharf 50 DILARA-HAT-JA-GESAGT`. Ein neuer Einsatz gilt sofort: Ist die Börse offen, kauft oder verkauft der Bot gleich die Differenz. An diesem Tag sind also zwei Orders normal.

### Die Befehle danach
| `sudo echtbot …` | Was passiert |
|---|---|
| `status` | nur ansehen. Nennt weder Kontostand noch Stückzahlen, darf also in den Chat |
| `alles_verkaufen` | **Notfall.** Verkauft sofort alles, was dem Bot gehört, und lässt ihn aus. Hängt er, macht es ein eigener Prozess. Reißt dabei die Verbindung ab, läuft der Verkauf trotzdem zu Ende. Im Zweifel noch einmal aufrufen: Der zweite wartet auf den ersten und sieht dann nach. Geht auch das nicht, sagt das Skript, dass nur noch die App hilft (`notfall.md`) |
| `stoppen` | Bot aus, die Position bleibt liegen. Sagt auch den Alarm des Wächters ab (nächster Abschnitt) |
| `entschaerfen` | zurück auf Stufe 1. Er läuft weiter und sieht zu. Wieder los: `scharf ZAHL DILARA-HAT-JA-GESAGT` |
| `starten` | Stufe 1, nach `stoppen` und `alles_verkaufen` (nach dem Kill-Switch im Dashboard erst `stoppen`). Danach wieder `scharf` |
| `meine_stuecke` | zeigt, was im Depot wem gehört |
| `schluessel < DATEI` | neuer Schlüssel oder neue `PUSH_URL`. Vorher `stoppen` |
| `aktualisieren COMMIT` | wie beim Übungs-Bot: erst daneben testen, dann umschalten, bei einem Fehler zurück. Die Stufe bleibt. Fällt mitten im Umschalten der Strom aus, startet der Bot nicht, `status` sagt ALARM, und aufs Handy kommt „NICHT GESTARTET“: dann denselben Befehl noch einmal |
| `entfernen` | Dienst weg, Schlüssel gelöscht, alles andere samt Journal in den Papierkorb unter `/opt/tradebot-echt`. Gehört dem Bot noch etwas, erst `alles_verkaufen` |

- **Verbindung weg, während ein Befehl läuft:** neu anmelden und `status`. `scharf`, `entschaerfen`, `stoppen`, `alles_verkaufen` und `aktualisieren` laufen von selbst zu Ende, sobald sie am Bot etwas ändern. Die anderen einfach noch einmal aufrufen, sie sagen selbst, wenn dafür erst etwas anderes nötig ist.
- **Im Dashboard des echten Bots nur ansehen.** „Start“ nach einem Kill-Switch kauft sofort wieder, ohne dass jemand nach Dilaras Ja fragt. Das Häkchen „auch fremde/manuelle Positionen“ verkauft auch Stücke, die als Dilaras eingetragen sind. Danach den Tunnel schließen: Solange er offen ist, könnte eine fremde Webseite im selben Browser „Start“ drücken.
- **Der Server war aus:** Nach dem Einschalten läuft der Bot in derselben Stufe weiter, auch scharf. Soll er das nicht, gleich `sudo echtbot stoppen`.
- **Eine Meldung endet mit „Datei löschen“:** erst in der App nachsehen (Tabelle „Sperren, die nur ein Mensch löst“), dann `sudo rm /opt/tradebot-echt/bot/data/order_unklar.json`. Die Datei des Not-Aus (`equity_guard.json`) nur auf Dilaras Ansage.
- **Was das Skript nicht sehen kann:** Vor `scharf` sucht es nach offenen Orders und nach Orders anderer Programme (`initiatedFrom`). Ein Bot auf dem Mac, der gerade nur wartet, gibt aber keine. Deshalb fragt es, ob dessen Schlüssel gelöscht ist.
- **Lesezugang:** `status-echt` zeigt dasselbe wie `status` oben, `daten-echt` holt `data/`. Darin steht der echte Kontostand: nie ins Repo, nie in den Chat. Damit der Server beides kennt, einmal `server/nur_lesen.sh` aus `main` neben `uebungsbot.sh` legen und `lesezugang` noch einmal aufrufen.
- **Passwort des Dashboards:** auf dem Server mit `sudo cat /etc/tradebot-echt/dashboard.env` ansehen, nie in den Chat.
- `server/probe_echt.sh` spielt alle Befehle auf einem Wegwerf-Rechner bei GitHub durch, auch jeden, der scheitern muss. `server/probe_echt_fehler.sh` nimmt dem Skript eine Kontrolle nach der anderen weg und zeigt, dass die Probe jede vermisst.

## Wächter: Alarm, wenn ein Bot auf dem Server verstummt
Ein totes Programm kann nicht mehr Bescheid sagen. Deshalb läuft es umgekehrt: Bei ntfy.sh liegt ständig ein fertiger Alarm, der erst in einer Stunde klingeln soll. Alle fünf Minuten sieht der Wächter (`server/waechter.py`) nach dem Bot und schiebt den Alarm weiter, solange er arbeitet. Stirbt das Programm, der Server oder das Netz, schiebt niemand mehr, und ntfy stellt den Alarm von selbst zu. Lebenszeichen heißt: Der letzte Durchlauf ist höchstens 15 Minuten her. Ist der Bot abgestürzt und von selbst neu gestartet, zählt das erst wieder, wenn er eine halbe Stunde durchhält. So löst ein einzelner Absturz nichts aus, aber ein Bot, der immer wieder abstürzt, fällt auf.

| Was los ist | Handelstag, 8:30 bis 17:30 Uhr | Sonst |
|---|---|---|
| „Kein Lebenszeichen“: Bot, Server oder Netz tot | 45 bis 60 Minuten nach dem letzten Durchlauf | nach gut 2 bis 3 Stunden. Zwischen 22:00 und 7:15 Uhr klingelt nichts, dann kommt er um 7:15 Uhr |
| „lebt, meldet aber seit … einen Fehler“ | nach 60 Minuten | am nächsten Handelstag um 8:30 Uhr |

- Jede Meldung kommt einmal. Arbeitet der Bot wieder, kommt genau eine Entwarnung. Ein Betrag steht in keiner.
- **Absicht löst nichts aus:** `stoppen`, `alles_verkaufen`, `entfernen` und der Kill-Switch sagen den Alarm ab. Ein Update, `scharf`, `entschaerfen` und ein Neustart des Servers sind fertig, bevor er klingelt. Wer den Dienst an den Skripten vorbei anhält (`systemctl stop`), bekommt einen Alarm, denn das sieht aus wie ein Absturz.
- **Warum beim Dauerfehler 60 Minuten?** Kurze Aussetzer von Trading 212 oder Yahoo vergehen von selbst. Länger soll eine Position nicht ohne Aufsicht sein, egal ob der Bot tot ist oder nur nichts zustande bringt. Abends und am Wochenende kann er ohnehin nichts tun, und Trading 212 hat dann Wartungen, deren Dauer niemand nennt. Deshalb erst um 8:30 Uhr, eine Dreiviertelstunde vor der ersten möglichen Order.
- **Grenzen:** Alles hängt an ntfy.sh, einem kostenlosen Dienst. Ist er während des Handels länger als eine halbe Stunde gestört, kann ein falscher Alarm kommen und danach die Entwarnung. Ist er genau dann weg, wenn der Bot stirbt, kommt der Alarm später oder gar nicht. Gehen nur seine Antworten verloren, kann dieselbe Meldung zwei- oder dreimal klingeln. Und ob der Bot richtig handelt, prüft der Wächter nicht, nur ob er läuft.
- **Auf dem Weg zum Handy geht zurzeit manches verloren** (Stand 2027-01-01): ntfy.sh stößt in der ersten Hälfte jeder Stunde, bis etwa 24 nach, an eine Grenze bei Google. Was dann klingeln soll, kommt auf dem iPhone und auf Android ohne „Sofortnachrichten“ oft zu spät oder gar nicht an. Das trifft jede Meldung, auch die des Bots selbst. ntfy arbeitet daran (github.com/binwiederhier/ntfy/issues/2249). Was hilft, steht bei „Wächter einschalten“, Schritt 1.
- **Rechnung:** ntfy.sh nimmt je Internet-Adresse 250 Meldungen am Tag an, und beide Bots teilen sich die des Servers. Jedes Verschieben zählt. Der Wächter verschiebt deshalb erst, wenn ein Fünftel der Frist um ist: im Handel alle 15 Minuten (9 Stunden mal 4 = 36), sonst alle 40 (rund 10). Das sind 46 am Handelstag, für beide Bots 92, an freien Tagen zusammen 46. Gut 150 bleiben für die Meldungen der Bots selbst. Mehr als 100 Anrufe am Tag macht kein Wächter, egal was schiefgeht.

### Alarm vom Wächter
**Kein Notfall, aber am selben Tag kümmern.** Ein Bot, der nicht läuft, gibt keine Order auf. Auf seine Position passt dann aber niemand auf: Er entscheidet einmal am Tag gegen 9:20 Uhr, und einen Stop im Markt gibt es nicht. Fehlt er einen Tag, bleibt die Position einen Tag länger liegen, als die Taktik will.

**Dilara, vom Handy:**
1. „vom Übungs-Bot“ ist Spielgeld und eilt nicht. Bei „vom echten Bot“ in der App nachsehen, ob er etwas hält. Hält er nichts, eilt es auch nicht.
2. Oliver Bescheid geben. Kamen beide Alarme kurz nacheinander, das dazusagen: Dann ist der Server weg, nicht nur ein Bot.
3. Kommt „Entwarnung“, ist alles vorbei.
4. Dauert es länger, und die Position soll nicht unbeaufsichtigt liegen: erst den API-Schlüssel löschen, dann in der App verkaufen (`notfall.md`).

**Oliver, am Computer:**
1. `ssh SERVER`. Klappt das nicht, in der Hetzner-Konsole nachsehen und den Server dort aus- und wieder einschalten. Danach starten beide Bots von selbst, in derselben Stufe wie vorher, und nach rund zehn Minuten kommt die Entwarnung. Kommt der Server nicht wieder: `server-verloren.md`.
2. Klappt die Anmeldung: `sudo echtbot status`, für den Übungs-Bot `bash uebungsbot.sh status`.

   | Da steht | Was du tust |
   |---|---|
   | „ALARM: …“ | Zuerst genau das, was dahinter steht (`entschaerfen` oder `aktualisieren COMMIT`). Ein Neustart hilft hier nicht: Auch ein Bot, der noch läuft, bliebe danach aus |
   | „Dienst: active“, aber „Bot antwortet nicht“, oder der letzte Durchlauf ist länger als 15 Minuten her | Er hängt. `sudo systemctl restart tradebot-echt` (Übungs-Bot: `tradebot-uebung`). Die Stufe bleibt |
   | „Dienst: activating“, „failed“ oder „inactive“ | Er startet nicht. Der Grund steht unten bei den Warnungen, zum Beispiel „NICHT GESTARTET: …“. Beheben, dann derselbe Befehl |
   | „Der Bot ist … abgestürzt und neu gestartet“ in der Zeile „Wächter:“ | Er stürzt immer wieder ab und sieht nur dazwischen gesund aus. Wie oft, steht hinter „Neustarts:“. Hält er eine halbe Stunde durch, kommt die Entwarnung von selbst. Sonst die Ausgabe von `status` in den Chat. Beim echten Bot steht unten hinter „ABGESTÜRZT“, wie er geendet hat |
   | „Letzter Fehler: …“ | Er lebt, kommt aber nicht weiter. Ist Trading 212 auch in der App gestört: warten. Sonst in den Tabellen oben nach der Meldung suchen, meist ist es eine Sperre, die nur ein Mensch löst |
   | Frischer Durchlauf, kein Fehler | Falscher Alarm. Warum, steht in der Zeile „Wächter:“. Heißt es dort „STEHT“: `sudo systemctl restart tradebot-echt-waechter.timer` |
3. Hilft das nicht: `df -h /` (ist die Platte voll?), dann `sudo reboot`. Nichts löschen, vor allem nicht `data/`.
4. Ist es danach noch unklar: die Ausgabe von `status` in den Chat. Darin steht weder ein Schlüssel noch der Kontostand.

### Wächter einschalten
- **Echter Bot:** Das macht `starten` von selbst, sobald `PUSH_URL` in `echt.env` steht (Umschalttag, Schritt 5).
- **Übungs-Bot:** aus, bis ihn jemand auf Olivers Ansage einschaltet. Am Bot selbst ändert das nichts, er läuft dabei weiter.
  1. Die App „ntfy“ aufs Handy, darin ein Thema mit langem, zufälligem Namen abonnieren (`.env.example`) und Mitteilungen erlauben. Beide Handys können dasselbe Thema nehmen. Wer den Namen kennt, liest mit, also nicht in den Chat und nicht ins Repo. Ist das Handy lautlos, ist es auch der Alarm.
     - **Android:** das Thema öffnen und im Menü „Sofortnachrichten aktivieren“. Dann kommt jede Meldung gleich an.
     - **iPhone:** App ab Fassung 1.10.1, dort in den Einstellungen „Firebase delivery“ auf „Directly to this device“. Am 2027-01-01 gab es sie erst zum Testen (TestFlight). Mit einer älteren ist auf den Alarm kein Verlass.
  2. In `uebungskonto.env` die Zeile `PUSH_URL=https://ntfy.sh/THEMA` ergänzen.
  3. In Git Bash, mit dem frischen `main`:
     ```
     scp server/uebungsbot.sh server/waechter.py server/tradebot-uebung-waechter.service server/tradebot-uebung-waechter.timer SERVER:
     ssh SERVER bash uebungsbot.sh schluessel < uebungskonto.env
     ssh SERVER bash uebungsbot.sh waechter
     ```
- **Ob er aufpasst,** zeigt `status` in der Zeile „Wächter:“. Richtig ist: „Der Alarm steht auf Di 05.01. um 11:04 Uhr und rückt weiter, solange der Bot arbeitet“. Bei „KEIN ALARM GESTELLT“ steht der Grund dahinter, meist fehlt die Adresse. Der Lesezugang zeigt die Zeile erst, wenn `lesezugang` mit der neuen `nur_lesen.sh` noch einmal aufgerufen wurde.
- **Einmal ausprobieren,** am Wochenende beim Übungs-Bot, dann fehlt im Übungslauf nichts: `sudo systemctl stop tradebot-uebung`, gut 2 bis 3 Stunden auf den Alarm warten, `sudo systemctl start tradebot-uebung`. Nach ein paar Minuten kommt die Entwarnung. Nicht `stoppen` nehmen, das sagt den Alarm ja ab. Beide Handys müssen klingeln, sonst bei Schritt 1 nachsehen.
- **Leere Meldung auf dem iPhone:** Nach `stoppen`, `waechter_weg` und dem Kill-Switch kann eine ohne Text auftauchen. Das ist ein Fehler der App (issues/1945) und heißt nur, dass der Alarm abgesagt ist.
- **Im Übungslauf** klingelt bei „Netz weg“ (30 Minuten) und beim Kill-Switch nichts. Hat ein Mensch die Stücke des Bots verkauft, sperrt der Käufe. Dauert das im Handel länger als eine Stunde, kommt „lebt, meldet aber seit … einen Fehler“. Das ist richtig so.
- **Anderes Thema:** erst `waechter_weg` (echter Bot: `stoppen`), dann `schluessel`, dann `waechter` (echter Bot: `starten`). Sonst klingelt auf dem alten Thema noch ein Alarm.
- **Abschalten** beim Übungs-Bot: `waechter_weg`. Nach `aktualisieren` läuft dort weiter die alte Fassung des Wächters, bis `waechter` noch einmal aufgerufen wird. Beim echten Bot kommt er mit jeder Fassung neu.

## Umschaltung Mac → Server (nur wenn Dilara es entscheidet)
Ablauf mit allen Befehlen: oben, „Der Umschalttag“. Der frühere Weg (`data/` und `.env` vom Mac übertragen) gilt nicht mehr: Der Bot auf dem Server hat eine andere Taktik, ein eigenes leeres Journal und einen eigenen Schlüssel.

## Geplante Agenten in Dilaras Claude-Konto
Tagesbericht (ca. 9:00) und News-Agent. Den Watchdog-Agenten hat Dilara löschen lassen.
