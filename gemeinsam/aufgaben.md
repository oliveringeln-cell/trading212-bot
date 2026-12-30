# Offene Aufgaben

Stand: 2026-12-30 · Gegliedert nach den Abteilungen aus `organisation.md`, Wichtigste je Abteilung oben. Erledigtes mit Datum nach unten unter „Erledigt“. Ideen ohne Auftrag gehören nach `vorschlaege.md`.
Am 2026-12-27 vom COS aufgeräumt: Erledigtes steht gekürzt unten, die Einzelheiten stehen in den genannten Berichten und PRs.

## Leitung
- noch nichts

## Strategie
- [ ] **Taktik-Suche „simulieren – mutieren“** (Auftrag Oliver 2026-12-27, läuft dauerhaft): Taktiken automatisch verändern, auf alten Kursen testen. Nur was Lern-, Prüf- und versiegelten Zeitraum übersteht, kommt in den Papierhandel. Regeln: `wissen/suchregeln.md`, Liste aller Versuche: `wissen/suchprotokoll.csv`. Suche 1 (PR #18) und Suche 2 (PR #22) sind fertig: Kandidat A bleibt der beste, D ist gleichauf, kein Durchbruch. Suche 3 („Marktbreite“, „Angst-Kurve“, „Kreditklima“) ist fertig (PR #39): Kein Frühwarner hilft nachweisbar. Suche 4 „Branchen-Rotation“ auf US-Branchen seit 1926 ist fertig (PR #41): je Risiko nicht besser als A. **Suche 5 „A auf Faktor-ETFs“** (Momentum, Qualität) ist fertig (Dilaras Claude, PR #47): kein Faktor-Basiswert nachweislich besser als A, Siegel zu. Olivers Claude hat unabhängig nachgerechnet und bestätigt das (`wissen/taktik-suche-5.md`). **Suche 6 „Trendfonds neben A“** ist fertig (PR #45): Mit echten Fonds bringt er praktisch nichts (2013–2020 0,57 statt 0,56 % im Monat bei gleichem Rücksetzer). Der Vorteil davor war zu rund drei Vierteln nur Zins. A bleibt. Mehr bringt es, das freie Geld bei Trading 212 verzinsen zu lassen, der Vorschlag liegt bei Dilara (`vorschlaege.md`).
- [ ] **Suche Einzelaktien** (C5 Momentum 12-1 mit Mitgliedern zum Stichtag, C6 geringe Schwankung / Nähe 52-Wochen-Hoch) nach `wissen/suchregeln.md`, Code `sim/aktien/`. Ergebnis (PR #24, nachgerechnet in PR #31, beide gemergt): keine der vier Familien besteht, Siegel nicht geöffnet. Die drei Funde aus der Prüfung von PR #31 (fremde Kurse unter `SW`, `IR` und weiteren Tickern, zu leichter Zufall, alter Zwischenspeicher) sind behoben (PR #34, gemergt 2026-12-29). Auch danach besteht keine Familie, C5 p 0,23. Weitere Varianten dieser vier lohnen nicht. Hinweis: Das Kerzen-Archiv hat die S&P-500-Mitgliederliste mit 418 Änderungen seit 1976 (`wissen/betrieb.md`).
- [ ] Aus dem Research-Tag noch ungetestet: IBS < 0,1 / > 0,9 auf einem Nasdaq-100-ETF (`wissen/research-videos-2026-12-18.md`). Hinten angestellt: Die verwandte Regel H2 (IBS < 0,2) fiel am 2026-12-18 durch, und das Siegel für IBS ist verbraucht. Turn-of-the-Month und SMA200-Band sind gerechnet (`wissen/backtests.md`).

## Simulation
- [x] **Nachtlauf im Replay:** Erledigt 2026-12-30. 6.270 Störungsläufe im Swing-Modus auf dem Stand von PR #35: 113 mit schwerem Verstoß, jeden hat der Bot selbst gemeldet. Zum Vergleich je 380 Läufe: `main` 135, davon 123 ungemeldet, PR #30 nur 7, alle gemeldet (`wissen/replay.md`).
- [ ] **Replay für den ETF-Modus:** gebaut. Der echte Bot bringt in zehn Jahren dasselbe wie die Rechnung (0,587 statt 0,589 % im Monat bei halbem Einsatz). In 1.500 Störungsläufen bricht der Stand von PR #35 (`9c76a93`) 21-mal eine Regel und meldet es jedes Mal selbst. Offen: Bericht fertig schreiben, prüfen, PR. (in Arbeit: Oliver, COS-Thread, Branch oliver/replay-etf)
- [ ] **ETF-Papierkonten auf Olivers PC ansehen** (Kandidat A, A mit halbem Einsatz, H1, D und „Halten“): Sie werden seit dem 2026-12-30 jeden Abend abgerechnet (PR #46, `wissen/betrieb.md`). Erster Blick nach fünf Handelstagen: stimmt `abgleich`, fehlt ein Tag? Ob D besser ist als A, zeigt das in ein paar Monaten nicht. (Oliver, COS-Thread)
- [ ] **ETF-Papierlauf auf dem Server starten:** Nachbau der Index-Taktiken (H1 und H1 mit Schwankungs-Bremse) mit Kursen des EUR-ETF. Code liegt auf `main` (PR #10, #15). Start heißt Merge nach `sim/paper`, das ändert den Server. Olivers Ja für den Server ist da (2026-12-30), kommt nach dem Umzug des Übungsbots. Damit kommt auch die geänderte Ausstiegsregel von Donchian-55 auf den Server, Datum dann in `stand.md` eintragen.
- [ ] Papier-Simulation mit 5 Aktien-Taktiken auf dem Server, bis rund 20 Handelstage (etwa 2027-01-14), dann gegen den Backtest vergleichen. Am 2026-12-30 auf dem Server nachgesehen: läuft seit 2026-12-15 ohne Lücke, bisher ein Trade (`orb_rvol`, AMZN am 2026-12-18, +0,26 %), die anderen vier Taktiken noch keiner. Bericht: `python -m sim.paper report`, bisher `wissen/papier-simulation-2026-12-15.md`.
- [ ] Kerzen-Archiv, Rest aus der Prüfung von PR #9: (1) Löcher mitten in einer Yahoo-Antwort melden, (2) Prüfbefehl „Intraday-Schluss gegen Tagesschluss, Abweichung über 3 %“ (z. B. rechnet Yahoo den Split bei IP doppelt).
- [ ] Oliver: kostenloses Alpaca-Konto anlegen (Paper-Schlüssel reicht) für 1-Minuten-Kerzen über mehr als 30 Tage. Variablen `ALPACA_API_KEY_ID` und `ALPACA_API_SECRET_KEY` in die lokale `.env`, dann `python -m sim.lab daten`. Ohne Eile: Zurzeit braucht keine Taktik Minutenkerzen.
- [ ] Ausführungsmodell gegen echte Käufe einstellen: `python -m sim.lab abgleich`, Vorschlag prüfen und in `sim/lab/ausfuehrung.json` eintragen. Sinnvoll erst ab rund 20 echten Trades.
- [ ] Walk-Forward/Hold-out für die Swing-Einstellung, die live läuft (US, 0,75 % Risiko).

## Entwicklung
- [ ] **PR #43 „Ein Merge statt fünf“:** #30, #35, #36, #38 und #40 zusammen, genau der Stand, mit dem der Bot im Übungskonto handeln soll. **Dilara hat am 2026-12-30 Ja gesagt**, auch zum Neustart des Mac-Bots danach (`entscheidungen.md`). **Fertig seit 2026-12-30** (Stand `61d7541`): alle Tests grün, Generalprobe und Umstiegsprobe bestanden. Nächster Schritt bei Dilaras Claude: rund 70 neue Zeilen lesen, auf dem Mac testen, mergen, Mac-Bot neu starten (Ablauf ganz unten in `uebergaben/offen/2026-12-27-oliver-an-dilara-runde-2.md`).
- [ ] **PR #30 „Alles zusammen“**, kommt mit #43, einzeln mergen muss ihn niemand: ein Merge statt elf, enthält #11, #12, #14, #16, #17, #19, #20 und #26 bis #29. Dilaras Claude hat #26 am Stand `f134687` geprüft: keine schweren Funde, Übungskonto ja. Seitdem sind gut 100 Zeilen dazugekommen (Stand `8230a9c`), Funde aus großen Zufallsrunden. Dilaras Claude hat sie am 2026-12-29 geprüft: keine schweren Funde, zwei kleine am PR #26. Dilaras Ja ist da (über #43).
- [ ] **Bot-Härtung (PR #19)** und **Funde aus ihrer Prüfung (PR #26, Stand `8230a9c`)**: fertig, stecken in PR #30. **Den Mac erst nach dem Merge neu starten.** Behoben ist alles, was die Prüfungen und die Zufallstests gefunden haben: Stücke eines Menschen im selben Titel, Teilausführungen, leer gemeldetes Depot, Kill und Pause nach einem Neustart. (in Arbeit: Oliver, COS-Thread)
- [ ] **ETF-Modus:** Der Bot stellt einmal am Tag den Anteil eines ETF auf das Ziel der Taktik (`strategy_mode = "etf"`). Ohne diese Einstellung ändert sich nichts. Steckt mit in PR #26 und #30. Beschreibung: `wissen/etf-modus.md` auf dem Branch. **Läuft seit 2026-12-30 mit Spielgeld** im Übungskonto (`stand.md`). (in Arbeit: Oliver, COS-Thread)
- [ ] **Mutationstests** (Auftrag Oliver 2026-12-27): absichtlich kleine Fehler in den Bot-Code einbauen und prüfen, ob unsere Tests sie finden. Überlebt ein Fehler, fehlt ein Test. Werkzeug und Anleitung liegen auf `main` (PR #21, `wissen/mutationstests.md`), die ersten Tests in PR #17. Nachtlauf 2026-12-28 über den ganzen Order-Code: 7.517 eingebaute Fehler, 82 % gefunden. Offen: Tests für die Lücken, Kill-Switch zuerst. (in Arbeit: Oliver, COS-Thread)
- [ ] **Nachlese zu #30 (PR #35, Stand `9bd4e10`):** rund 80 seltene Fehler aus den großen Zufallsrunden, den Prüfungen und den Mutationstests, jeder mit Test. Fertig, kommt mit #43. Ab jetzt ändert ihn nur noch ein schwerer Fehler, den der Bot nicht selbst meldet. Von Dilaras Claude am 2026-12-30 gelesen (Stand `4fcce84`, Review am PR): kein Fund, drei kleine Hinweise, Tests auf dem Mac 43 von 44 grün (rot nur numpy). Die rund 70 Zeilen danach haben zwei Prüf-Agenten von hier gelesen, ihre Funde sind behoben. (Branch oliver/nachlese)
- [ ] **Generalprobe auf dem Mac:** einmal mit dem venv des Macs laufen lassen, bevor der Live-Bot mit dem neuen Code neu startet. Auftrag an Dilaras Claude mit Aufruf: ganz unten in `uebergaben/offen/2026-12-27-oliver-an-dilara-runde-2.md`. Erledigt 2026-12-30: auf dem Mac bestanden (Stand `17a026c`, 72 Prüfungen, Exit 0, `wissen/generalprobe.md`). Vor dem Neustart mit dem endgültigen Stand von #30/#35 noch einmal laufen lassen.
- [ ] **Tagesmeldung des Bots:** einmal am Tag eine kurze Nachricht, dass er lebt und was er getan hat. Auftrag an Dilaras Claude, ganz unten in `uebergaben/offen/2026-12-27-oliver-an-dilara-runde-2.md`. Fertig: **PR #40** (Basis `oliver/alles-zusammen` mit #36 und #38), Standard aus. Von Olivers COS am 2026-12-30 freigegeben, wartet auf den Merge von #30, #35, #36, #38 und auf Dilaras Ja. (Dilaras Claude, Branch `dilara/tagesmeldung`)
- [ ] PR #11 (Dashboard verliert `market`), #12 (Standardwerte `config.py`), #14 (README): alle von Olivers COS geprüft und freigegeben, stecken in PR #30.
- [ ] **Dashboard zeigt die letzten 20 Meldungen** aus `data/notifications.jsonl` (Zeit, Titel, Text), damit sie auf dem Server jemand sieht (Auftrag Oliver 2026-12-28). **PR #28**, von Olivers COS geprüft und freigegeben, steckt in PR #30.
- [ ] **Dashboard: Feld für den ETF-Modus** (PR #36), **klare Meldungen statt Fehler 500** (PR #38) und die **Tagesmeldung „Bot lebt“** (PR #40): fertig, von Olivers COS freigegeben, kommen mit PR #43.
- [ ] **Tests sollen ihre Temp-Ordner selbst löschen** (klein, nur `tests/`, nach PR #43): Die Zufallsläufe ließen auf Olivers PC in drei Tagen rund 500.000 Ordner in `%TEMP%` liegen. Windows hielt sie teils im Speicher, das kostete mehrere GB. Am 2026-12-30 von Hand aufgeräumt. (Oliver, COS-Thread)
- [ ] Datenhub auf dem Server: Yahoo blockt den `urllib`-Abruf (HTTP 429). Auf `yfinance` umstellen, dann Dienst `tradebot-datahub` wieder einschalten (`wissen/fallen.md`). Dazu festlegen, wie alt ein Kurs höchstens sein darf.
- [ ] Tägliche Auswertung automatisieren. Auf dem Server fehlt dafür ein Weg, Oliver zu benachrichtigen (`vorschlaege.md`).

## Review
- noch nichts

## Nachrichten
- noch nichts

## Betrieb
- [ ] **Sauberer Bot auf dem Server bis 2027-01-03**, der mit der bis dahin besten Taktik handelt (Ziel Oliver 2026-12-27). Der Reihe nach: Härtung und ETF-Modus geprüft, Replay und Mutationstests grün, Start mit dem Übungskonto (erledigt 2026-12-30), Umzug auf den Server (erledigt 2026-12-30, 14:00), jetzt: sauberer Übungslauf ab 2027-01-04 (was „sauber“ heißt und das Zeugnis dazu: `wissen/uebungslauf.md`, Vorschlag, **Dilara entscheidet**). Echtes Geld erst auf Dilaras Ansage im Chat, erst Mac aus, dann Server an. (in Arbeit: Oliver, COS-Thread)
- [ ] **Übungsbot auf dem Server, Skripte (PR #27):** Einrichten, Umschalten, Zurücknehmen, Status. Ändert am Server nichts, solange niemand sie dort startet. Fertig, alle zehn Punkte aus dem Review von Dilaras Claude sind drin, Generalprobe auf einem Ubuntu-Rechner von GitHub bestanden. Seit 2026-12-30 auf dem Server im Einsatz, kommen mit PR #43 nach `main`. Offen: PR #49 (ein zweiter Schlüssel, der nur nachsehen darf, dann muss Oliver nicht jedes Mal die Passphrase eingeben). (in Arbeit: Oliver, COS-Thread)
- [ ] Oliver: Dashboard auf dem Server einmal per SSH-Tunnel ansehen (Dienst läuft seit 2026-12-14 ohne Handel).
- [ ] Dilaras Zugang zum Server: Sie erzeugt einen eigenen SSH-Schlüssel und schickt nur den öffentlichen Teil.
- [ ] Dilara: prüfen, ob das alte GitHub-Token, das in einem Screenshot zu sehen war, gelöscht ist.
- [ ] 2FA bei Hetzner und GitHub bestätigen.
- [ ] Broker-Stop beim ersten echten Trade kontrollieren. Bisher nur mit nachgebautem Broker getestet.
- [ ] **Vor echtem Geld einmal messen** (Fund von Dilaras Claude): Steht `initiatedFrom` auch in der Liste der **offenen** Orders? Laut Doku von Trading 212 ja (nachgelesen 2026-12-29), gemessen ist es nur in der Historie. Dazu in der App im Übungskonto eine Limit-Order weit weg vom Kurs anlegen, dann einmal `GET /equity/orders`. Fehlt das Feld, könnte der Bot den Stop eines Menschen für seinen halten.
- [ ] Umschaltung Mac → Server, erst auf Dilaras Entscheidung (Ablauf in `wissen/betrieb.md`).

## Erledigt
- 2026-12-30 **Spread von SXRV gemessen** (Xetra, 9:00 bis 14:00 Uhr, 116 Abrufe bei Yahoo): im Mittel 0,026 % für Kauf und Verkauf zusammen, um 9:15 Uhr genauso viel wie mittags. Gerechnet wird mit 0,1 %, das ist also vorsichtig. Andere: XNAS und EQQQ 0,03 bis 0,05 %, SXR8 0,02 %, EXS1 0,03 bis 0,05 %, 4GLD 0,04 %. Der erste Kauf im Übungskonto kam genau zum Kaufkurs der Börse. Grenze: ein einziger, ruhiger Tag. Ob Trading 212 später etwas aufschlägt, zeigt der Punkt „Kosten“ im Zeugnis.
- 2026-12-30 **Übungsbot auf den Server umgezogen** (14:00, nur Spielgeld, auf Olivers Ansage). Eingerichtet mit `server/uebungsbot.sh`, alle sieben Tests dort grün. Der Server bekommt von Yahoo dieselben Kurse wie der PC und rechnet dasselbe Ziel aus.
- 2026-12-30 PR #46 gemergt: Kandidat D hat ein eigenes Papierkonto, und ein Befehl rechnet alle fünf ETF-Papierkonten am Abend ab. Läuft auf Olivers PC (`wissen/betrieb.md`).
- 2026-12-30 Dilara: Practice-API-Schlüssel (Übungskonto) für den Server erzeugt und direkt an Oliver übergeben (Bestätigung im Chat). Seit 2026-12-30, 14:00, auf dem Server eingetragen.
- 2026-12-30 PR #41 gemergt: Taktik-Suche 4, 93 Varianten mit US-Branchen seit 1926. Je Risiko nicht besser als Kandidat A (`wissen/taktik-suche-4.md`). Geprüft von Dilaras Claude, die Hinweise sind drin. Neue Regel: Das Siegel geht nur auf, wenn ein Kandidat schon bis 2020 besser als A war (`wissen/suchregeln.md`). Dazu A auf US-Kursen seit 1927 nachgerechnet (`wissen/a-auf-branchen.md`).
- 2026-12-30 PR #42 gemergt: Zeugnis für den Übungslauf (`python -m sim.uebung zeugnis`). Es rechnet jeden Tag und jede Order des Übungs-Bots nach und sagt SAUBER, NOCH OFFEN oder NICHT SAUBER (`wissen/uebungslauf.md`). Geprüft von einem Prüf-Agenten, seine Vorschläge sind drin.
- 2026-12-30 PR #37 gemergt: Generalprobe, das echte Programm in echter Zeit gegen ein nachgebautes Trading 212, mit Absturz, Netzausfall und Kill-Switch. Der Stand von PR #35 besteht drei Handelstage, vier absichtlich kaputte Bots fallen durch (`wissen/generalprobe.md`).
- 2026-12-30 PR #39 gemergt: Taktik-Suche 3, 108 Varianten mit Frühwarnern, keiner hilft nachweisbar, Kandidat A bleibt (`wissen/taktik-suche-3.md`). Neue Regel „Passt die Probe zur Idee?“ in `wissen/suchregeln.md`.
- 2026-12-29 PR #34 gemergt: `sim/aktien` ohne fremde Kurse und mit strengerem Zufallsvergleich (Dilaras Claude), keine Familie besteht.
- 2026-12-29 PR #33 gemergt: `sim/suche` zählt Rechenreste nicht mehr als Verkauf, der Test lief auf dem Mac nicht jedes Mal. Geprüft von Dilaras Claude.
- 2026-12-29 PR #31 gemergt: `sim/aktien` ohne die zwei Fehler aus der Nachprüfung, keine Familie besteht. Geprüft von einem Prüf-Agenten, neue Punkte oben unter „Suche Einzelaktien“.
- 2026-12-29 PR #32 gemergt: Kandidat D („Geteiltes Konto“) gegengerechnet (Dilaras Claude), alle Prüfpunkte genau getroffen, gleichauf mit A, nicht besser (`wissen/gegenrechnung-d.md`). Die vier fehlenden ETFs sind über die API bestätigt.
- 2026-12-28 Format der Order-Historie gemessen (PR #29, ein GET am echten Konto, Dilaras Claude): eine Zeile je Order, `filledQuantity` = Gesamtmenge, Verkäufe mit Minus. Teilausführungen kamen nicht vor. `wissen/architektur.md`.
- 2026-12-28 PR #24, #25 gemergt (nur `sim/`, Tests, `gemeinsam/`), mit Prüf-Agent, Tests grün auf Windows, Ubuntu und Mac: Einzelaktien-Suche, Nacharbeit am Replay.
- 2026-12-28 PR #21, #22, #23 gemergt (nur `sim/`, Tests, `gemeinsam/`), jeweils mit Prüf-Agent und grünen Tests: Mutations-Werkzeug, Taktik-Suche 2, Replay. Den direkten Push von Dilaras Claude (`d79d7f1`, `1c3aa42`) angesehen: in Ordnung.
- 2026-12-27 PR #18 gemergt: Taktik-Suche 1 mit 2.458 Varianten, geprüft und zweimal unabhängig nachgerechnet (`wissen/taktik-suche-1.md`).
- 2026-12-27 Schlüssel für das Übungskonto liegt auf Olivers PC und ist geprüft: Konto in EUR, Lesen und Orders erlaubt (nur gegen das Übungskonto getestet, Messwerte in `wissen/architektur.md`).
- 2026-12-28 Kandidat A gegengerechnet (Dilaras Claude): alle Prüfpunkte genau getroffen, 1,081 % / −15,60 % (2013–2020), 1,179 % / −12,40 % (ab 2021), Calmar 0,88 / 1,22 (`wissen/gegenrechnung-a.md`). Versehentlich direkt auf `main` gepusht statt PR (nur `sim/gegen/`, Test, `gemeinsam/`).
- 2026-12-27 PR #15 gemergt: Papierhandel für „H1 mit Schwankungs-Bremse“ (Kandidat A).
- 2026-12-27 PR #10 gemergt: H1 „Nasdaq-100 in Dritteln“ als Papierhandel mit EUR-ETF. Nachrechnung: `wissen/h1-nachrechnung-2026-12-27.md`.
- 2026-12-27 PR #9 gemergt: Kerzen-Archiv, läuft seit 2026-12-19 täglich auf Olivers PC (`wissen/betrieb.md`).
- 2026-12-27 PR #13 gemergt: Gegenrechnung H1 von Dilaras Claude, Zahlen bestätigt, Calmar-Gate 2013–2020 verfehlt (`wissen/gegenrechnung-h1.md`).
- 2026-12-27 PR #7 gemergt: Kosten-Schwelle je Taktik, Zukunftsblick-Test, H1/H2/H3, Abschalter, Fixes aus den Prüfungen von PR #4 und #5 (`wissen/backtest-kostenschwelle-2026-12-19.md`).
- 2026-12-27 PR #3 gemergt: Skill „Ideen verteilen“, Gliederung nach Abteilungen.
- 2026-12-27 Journal ausgewertet: alle 49 Trades stammen aus dem alten Intraday-Bot, 0,5 % je Rundreise plausibel (`wissen/journal-abgleich-2026-12-27.md`). Seit 2026-10-16 kein Trade, weil der US-Marktfilter aus ist.
- 2026-12-27 Fakten aus der Trading-212-API (`wissen/architektur.md`, `wissen/etf-liste.csv`).
- 2026-12-27 Tagesziel-Bot beendet: Papier −1,9 % und −0,4 %, Backtest schon ohne Kosten negativ (`wissen/papier-tagesziel-2026-12-15.md`).
- 2026-12-18 PR #4, #5, #6 gemergt: 5 Papier-Taktiken, Taktik-Labor, Tagesziel-Bot.
- 2026-12-18 Leitungsvorlage „Ziel 3 % pro Monat“, daraus Dilaras Entscheidung für 1 % pro Monat (`entscheidungen.md`).
- 2026-12-14 Server-Dienst dauerhaft eingeschaltet, ohne Handel (keine Schlüssel, `practice`, Engine aus). Dashboard antwortet auf `127.0.0.1:8000` (Olivers Claude, auf Olivers Ansage).
- 2026-12-14 Rollen „Wer entscheidet was“ von Dilara bestätigt.
- 2026-12-14 Server auf `main` (`29a39c0`) und `settings.local.json` umgestellt (`{"auto_start": false}`), alle drei Tests bestanden, Prüfung „OK“. Dienst bleibt aus (Olivers Claude, auf Olivers Ansage).
- 2026-12-14 Mac-Live-Ordner auf `main`, Umstieg auf `settings.local.json`, Tests bestanden, Bot auf Dilaras Ansage neu gestartet (Dilaras Claude).
- 2026-12-14 PR #1 (gemeinsames Gedächtnis, T3-Ablauf) von Dilaras Claude geprüft und auf Dilaras Ansage gemergt.
- 2026-12-14 PR #2 (`settings.json` trennen, Oliver) geprüft, alle drei Tests bestanden, gemergt.
- 2026-12-12 Dilaras Mac-Stand in `main` übernommen.
- 2026-12-12 Server eingerichtet, Bot installiert, beide Testskripte dort bestanden.
