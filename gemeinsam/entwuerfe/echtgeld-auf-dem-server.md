# Entwurf: echtes Geld auf dem Server

Stand: 2026-12-30 · Vorschlag von Olivers COS, **nicht entschieden** · Entscheiden wird Dilara, und zwar erst nach einem sauberen Übungslauf und auf eigene Ansage im Chat (`../entscheidungen.md`, 2026-12-27)

**Kurz:** Was bis dahin noch fehlt und wie der Umschalttag abläuft. Frühester Termin ist Anfang Februar, denn der Übungslauf braucht 20 Handelstage ab dem 4. Januar. Nichts hier passiert von selbst.

## Was noch fehlt
| Was | Wer | Stand |
|---|---|---|
| Übungslauf mit dem Urteil SAUBER (`../wissen/uebungslauf.md`), frühestens am 29. Januar | der Bot, ausgewertet von Olivers Claude | läuft ab 4. Januar |
| Messlatte bestätigen oder ändern (drei Fragen in `uebungslauf.md`) | Dilara | offen |
| PR #43, #49 und #52 auf `main` | Dilaras Claude liest, Dilara sagt Ja | #43 liegt fertig da |
| Skript für den echten Bot auf dem Server (`server/echtbot.sh`). `server/uebungsbot.sh` nimmt mit Absicht nur das Übungskonto an | Olivers Claude baut, Dilaras Claude prüft | gebaut und bei GitHub geprobt (2027-01-01, Zweig `oliver/echtbot`). Fehlt: Prüfung und Dilaras Ja |
| Festlegen, mit welcher Fassung es losgeht. Das Skript nimmt nur Handelscode, der mindestens 7 Tage beim Übungs-Bot lief, und welche dort gerade läuft, steht in `../stand.md`. Kommt vorher noch eine Änderung daran auf `main`, muss der Übungs-Bot erst umsteigen. Ob der Übungslauf dann von vorn zählt, ist Frage 3 in `uebungslauf.md` | Dilara und Oliver | offen |
| Einmal messen, ob Trading 212 bei offenen Orders sagt, wer sie aufgegeben hat. Fehlt das, könnte der Bot eine Order von Dilara für seine halten | im Übungskonto, eine Minute in der App | offen |
| Meldungen aufs Handy (steckt in #43, aus). Bei echtem Geld sollte niemand erst auf dem Server nachsehen müssen | Dilara und Oliver, je eine App | offen |
| Alarm aufs Handy, wenn Bot, Server oder Netz ganz ausfallen (`server/waechter.py`, `../wissen/betrieb.md`, „Wächter“). Vorher im Januar am Übungs-Bot ausprobieren | Olivers Claude baut, Dilaras Claude prüft, Oliver schaltet ihn ein | gebaut und bei GitHub geprobt (2027-01-01, Zweig `oliver/waechter`). Fehlt: Prüfung, dieselbe App wie in der Zeile darüber und ein echter Alarm am Übungs-Bot, der auf beiden Handys klingelt (iPhones bekommen zurzeit nicht jede Meldung, `../wissen/betrieb.md`, „Wächter“) |
| Freistellungsauftrag und Zinsen auf freies Geld einschalten (`../vorschlaege.md`, Leitung) | Dilara, zwei Klicks | offen |
| Notfall einmal geübt: Schlüssel des Übungskontos in der App löschen (`../wissen/notfall.md`) | Dilara oder Oliver, am letzten Übungstag | offen |

## Der Umschalttag
Am besten an einem Abend nach 17:30 Uhr oder am Wochenende, dann handelt niemand. Die genauen Befehle: `../wissen/betrieb.md`, „Der Umschalttag“.
1. **Mac aus.** Dilara beendet den Bot dort. Hält er noch eine Position, erst verkaufen oder warten.
2. **Schlüssel des Macs löschen**, in der App. Danach kann der Mac nicht mehr handeln, auch wenn ihn jemand aus Versehen startet. Das ist sicherer als jede Einstellung im Programm.
3. **Neuen Schlüssel anlegen**, Name „Server“, nur für die Adresse des Servers („Restrict access to trusted IPs“). Dilara gibt ihn direkt an Oliver, wie beim Übungskonto.
4. **Einrichten.** Oliver gibt den Server frei. Der echte Bot bekommt einen eigenen Ordner, einen eigenen Dienst und ein eigenes, leeres Journal. Der Übungs-Bot läuft daneben weiter, mit seinem eigenen Konto.
5. **Kontrolle vor dem Start** (macht das Skript, sonst startet nichts): echtes Konto, ETF-Modus, Einsatz nicht höher als vereinbart, Not-Aus bei 10 % an, der Schlüssel des Übungskontos ist es nicht.
6. **Start in zwei Stufen.** Erst sieht der Bot nur zu, und beide vergleichen seine Anzeige mit der App. Scharf geschaltet wird nur auf Dilaras Ansage. Die erste Order kommt am nächsten Handelstag gegen 9:20 Uhr, und nur wenn die Taktik dann investiert sein will.

## Danach
- **Erste Woche mit 10 % Einsatz,** erst dann 50 %. Kosten und Tempo im echten Konto kennt noch niemand.
- Jeden Abend dieselbe Kontrolle wie im Übungslauf. Dafür braucht das Zeugnis einen zweiten Schlüssel, der nur lesen darf (beim Anlegen auswählen), und es muss das echte Konto erst noch annehmen: `sim/uebung` fragt bisher nur das Übungskonto. Bis dahin sagt `sudo echtbot pruefen`, ob ein anderes Programm am Konto handelt, und ein Mensch vergleicht die Orders in der App mit dem Journal in `status`.
- Der Übungs-Bot bleibt an. Neue Fassungen laufen zuerst bei ihm, frühestens eine Woche später im echten Konto.

## Was man wissen muss
- Mit halbem Einsatz brachte die Taktik seit 2013 rund 0,6 % im Monat, der größte Rücksetzer war 8 %. Im Nachbau bis 1972 zurück gab es auch 15 %. Dann hätte der Not-Aus bei 10 % alle neuen Käufe gesperrt (verkaufen darf der Bot weiter), und jemand hätte entscheiden müssen, wie es weitergeht.
- Von 2000 bis 2012 brachte sie fast nichts. Ein paar schlechte Jahre am Stück sind möglich.
- Der Bot hat in dieser Taktik keinen Stop im Markt. Fällt der Nasdaq über Nacht um 10 %, verliert ein Konto mit 50 % Einsatz 5 %.

## Fragen an Dilara (erst, wenn der Übungslauf fertig ist)
1. Echtes Geld für diese Taktik, ja oder nein? Den Betrag bitte nicht ins Repo schreiben, es ist öffentlich.
2. Einsatz: erste Woche 10 %, danach 50 %?
3. Der Swing-Bot auf dem Mac bleibt danach aus? Empfehlung: ja. Zwei Bots auf einem Konto gehen nicht, und die Swing-Taktik verdient nichts (`../wissen/replay.md`).
